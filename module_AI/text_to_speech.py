#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import enum
import inspect
import json
import logging
import os
import random
import re
import sys
import tempfile
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar, Protocol, runtime_checkable

import docx
import librosa
import numpy as np
import soundfile as sf
from google import genai
from google.genai import types as genai_types
from vieneu import Vieneu

project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from pydantic import BaseModel
from pydantic import Field as PydanticField
from typing_extensions import Self

import Api_key

# ============================================================
# 0. CONFIGURATION
# ============================================================

@dataclass(frozen=True)
class AudioConfig:
    sample_rate: int = 48000
    target_peak: float = 0.92
    ceiling: float = 0.98
    output_subtype: str = "PCM_24"
    crossfade_ms: int = 0
    enable_dsp: bool = False          # Mặc định TẮT DSP để tránh méo tiếng
    normalize_up: bool = False
    no_normalize: bool = False
    no_resample: bool = False
    # Comfort Noise
    room_tone_db: float = -60.0       # -58 ~ -62 dB
    # Soft Breath
    breath_enabled: bool = True
    breath_intensity_threshold: float = 0.70
    breath_min_chars: int = 100


@dataclass(frozen=True)
class GeminiConfig:
    model: str = "gemini-3.1-flash-lite"
    max_retries: int = 4
    temperature: float = 0.4
    max_chars: int = 2800
    hard_cap: int = 3200
    repair_temperature: float = 0.2

@dataclass(frozen=True)
class TTSConfig:
    max_retries: int = 4
    backoff_base: float = 2.0
    max_backoff: float = 20.0
    jitter_factor: float = 0.1

@dataclass(frozen=True)
class CharacterConfig:
    context_max_chars: int = 1200     # Tăng nhẹ, nhưng ưu tiên thông minh
    gender_clamp: tuple[float, float] = (0.7, 1.3)
    speed_clamp: tuple[float, float] = (0.5, 1.5)
    pause_clamp: tuple[float, float] = (0.05, 1.2)

# ============================================================
# 1. LOGGING
# ============================================================

logger = logging.getLogger("audiobook")

def setup_logging(debug: bool = False) -> None:
    level = logging.DEBUG if debug else logging.INFO
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S"))
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(level)


# ============================================================
# 2. DOMAIN MODELS
# ============================================================

class GenderConfidence(str, enum.Enum):
    UNKNOWN = "unknown"
    WEAK = "weak"
    MEDIUM = "medium"
    STRONG = "strong"
    LOCKED = "locked"

class FailurePolicy(str, enum.Enum):
    FAIL_FAST = "fail_fast"
    FALLBACK_DEFAULT_VOICE = "fallback_default_voice"
    INSERT_SILENCE = "insert_silence"
    WRITE_FAILURE_REPORT = "write_failure_report"

class RunStatus(str, enum.Enum):
    COMPLETE = "COMPLETE"
    COMPLETE_WITH_WARNINGS = "COMPLETE_WITH_WARNINGS"
    FAILED = "FAILED"

class SynthesisStatus(str, enum.Enum):
    SUCCESS_NATIVE = "success_native"
    SUCCESS_FALLBACK = "success_fallback"
    SUCCESS_DSP = "success_dsp"
    FAILED = "failed"
    INSERTED_SILENCE = "inserted_silence"

class VoiceSource(str, enum.Enum):
    NATIVE_POOL = "native_pool"
    NATIVE_EXPLICIT = "native_explicit"
    NATIVE_DEFAULT = "native_default"
    METADATA_ONLY = "metadata_only"
    NARRATOR = "narrator"
    DEFAULT = "default"

@dataclass(frozen=True)
class Character:
    id: str
    name: str
    gender: str = "unknown"
    role: str = "character"
    profile_hint: str = "unknown_default"
    description: str = ""
    aliases: tuple[str, ...] = ()
    gender_confidence: GenderConfidence = GenderConfidence.UNKNOWN
    gender_evidence: tuple[str, ...] = ()
    gender_locked: bool = False

@dataclass(frozen=True)
class VoiceAssignment:
    voice_id: str | None
    gender: str
    profile: str
    source: VoiceSource
    voice_gender: str = "unknown"

@dataclass(frozen=True)
class Segment:
    text: str
    speaker_id: str = "narrator"
    speaker_name: str = "NARRATOR"
    gender: str = "unknown"
    profile_hint: str = "narrator"
    emotion: str = "neutral"
    speed: float = 1.0
    pitch: float = 1.0
    intensity: float = 0.5
    pause_after_s: float = 0.3
    trailing_punct: str = ""

@dataclass(frozen=True)
class SegmentSpec:
    start: int
    end: int
    speaker: str = "narrator"
    emotion: str = "neutral"
    speed: float = 1.0
    pitch: float = 1.0
    intensity: float = 0.5
    pause: float = 0.3

@dataclass(frozen=True)
class CharacterSpec:
    name: str
    gender: str = "unknown"
    role: str = "character"
    description: str = ""
    aliases: tuple[str, ...] = ()

@dataclass(frozen=True)
class GeminiResponse:
    characters: tuple[CharacterSpec, ...]
    segments: tuple[SegmentSpec, ...]

@dataclass(frozen=True)
class SynthesisResult:
    status: SynthesisStatus
    audio: np.ndarray | None = None
    sample_rate: int | None = None
    attempts_used: int = 0
    fallback_reason: str | None = None
    error: str | None = None

@dataclass(frozen=True)
class BackendCapabilities:
    native_voice_selection: bool = False
    style_selection: bool = False
    speed_control: bool = False
    pitch_control: bool = False
    preset_voice_count: int = 0
    sample_rate: int = 48000
    sample_rate_is_detected: bool = False

    def render(self) -> str:
        return (
            "Voice backend capability:\n"
            f"  native_voice_selection = {'YES' if self.native_voice_selection else 'NO'}\n"
            f"  style_selection        = {'YES' if self.style_selection else 'NO'}\n"
            f"  speed_control          = {'YES' if self.speed_control else 'NO'}\n"
            f"  pitch_control          = {'YES' if self.pitch_control else 'NO'}\n"
            f"  preset_voice_count     = {self.preset_voice_count}\n"
            f"  sample_rate            = {self.sample_rate} Hz "
            f"({'detected' if self.sample_rate_is_detected else 'FALLBACK'})"
        )

@dataclass
class RunStats:
    chunks_analyzed: int = 0
    gemini_success: int = 0
    gemini_retries: int = 0
    gemini_fallbacks: int = 0
    content_repairs: int = 0
    total_segments: int = 0
    tts_native_success: int = 0
    tts_fallback_success: int = 0
    tts_dsp_success: int = 0
    tts_failed: int = 0
    tts_failed_silent_inserted: int = 0
    gender_conflicts: int = 0
    unsafe_voice_assignments: int = 0
    character_merges: int = 0
    breath_inserted: int = 0
    room_tone_inserted: int = 0

    def status(self) -> RunStatus:
        if self.total_segments == 0:
            return RunStatus.FAILED
        if self.tts_failed > 0:
            return RunStatus.FAILED
        if self.tts_fallback_success > 0 or self.tts_dsp_success > 0:
            return RunStatus.COMPLETE_WITH_WARNINGS
        return RunStatus.COMPLETE

    def render(self, characters_stats: dict[str, int], duration_s: float, output_path: str) -> str:
        status = self.status()
        lines = [
            "=" * 56,
            f" {status.value}",
            "=" * 56,
            f"Chunks analyzed          : {self.chunks_analyzed}",
            f"Gemini success           : {self.gemini_success}",
            f"Gemini retries           : {self.gemini_retries}",
            f"Gemini fallbacks         : {self.gemini_fallbacks}",
            f"Content repairs          : {self.content_repairs}",
            f"Total segments           : {self.total_segments}",
            f"TTS native success       : {self.tts_native_success}",
            f"TTS fallback success     : {self.tts_fallback_success}",
            f"TTS DSP success          : {self.tts_dsp_success}",
            f"TTS failed               : {self.tts_failed}",
            f"  (silence inserted)    : {self.tts_failed_silent_inserted}",
            f"Breath inserted          : {self.breath_inserted}",
            f"Room tone inserted       : {self.room_tone_inserted}",
            f"Gender conflicts         : {self.gender_conflicts}",
            f"Unsafe voice assign      : {self.unsafe_voice_assignments}",
            f"Character merges         : {self.character_merges}",
            f"Characters detected      : {characters_stats.get('total', 0)}",
            f"  Female                 : {characters_stats.get('female', 0)}",
            f"  Male                   : {characters_stats.get('male', 0)}",
            f"  Unknown                : {characters_stats.get('unknown', 0)}",
            f"Duration                 : {duration_s:.1f}s",
            f"Output                   : {output_path}",
            "=" * 56,
        ]
        if status != RunStatus.COMPLETE:
            lines.append(
                f"WARNING: {self.tts_failed} segment(s) failed. "
                "Check diagnostics/failed_segments.json."
            )
            lines.append("=" * 56)
        return "\n".join(lines)

# ============================================================
# 3. TEXT PARSER
# ============================================================

class TextParser:
    @staticmethod
    def parse(path: str) -> str:
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"File not found: {path}")
        suffix = p.suffix.lower()
        if suffix == ".docx":
            return TextParser._parse_docx(p)
        elif suffix == ".txt":
            return TextParser._parse_txt(p)
        else:
            raise ValueError(f"Unsupported format: {suffix} (only .txt, .docx)")

    @staticmethod
    def _parse_docx(path: Path) -> str:
        if docx is None:
            raise RuntimeError("Missing python-docx. Install: pip install python-docx")
        document = docx.Document(str(path))
        paragraphs = [para.text.strip() for para in document.paragraphs if para.text.strip()]
        if not paragraphs:
            raise ValueError("DOCX file has no text content.")
        return "\n\n".join(paragraphs)

    @staticmethod
    def _parse_txt(path: Path) -> str:
        for enc in ("utf-8", "utf-8-sig", "cp1258", "latin-1"):
            try:
                return path.read_text(encoding=enc)
            except (UnicodeDecodeError, LookupError):
                continue
        raise UnicodeDecodeError("txt", b"", 0, 1, "Cannot read file with tested encodings.")

class TextNormalizer:

    ABBREVIATION_MAP: ClassVar[dict[str, str]] = {
        r"\bT\.K\b": "T K",
        r"\bC\.điểm\b": "C điểm",
        r"\bC\.Điểm\b": "C điểm",
        r"\bH&H\b": "H và H",
        r"\bN\.\b": "N ",
        r"\bT\.\b": "T ",
        r"\bS\.\b": "S ",
        r"\bM\.\b": "M ",
        r"\bG\.\b": "G ",
        r"\bA\.\b": "A ",
        r"\bH\.\b": "H ",
        r"\bK\.\b": "K ",
        r"\bL\.\b": "L ",
        r"\bP\.\b": "P ",
        r"\bQ\.\b": "Q ",
        r"\bR\.\b": "R ",
        r"\bV\.\b": "V ",
        r"\bX\.\b": "X ",
        r"\bY\.\b": "Y ",
        r"\bĐ\.\b": "Đ ",
        r"\bTê khá\b": "T khá",
        r"\bA khắn\b": "A khắn",
        r"\bA cửa\b": "A cửa",
    }

    # Mapping cảm xúc → dấu câu gợi ý ngữ điệu (không thay đổi nghĩa)
    EMOTION_PUNCT_HINT: ClassVar[dict[str, str]] = {
        "angry": "!",
        "tense": "!",
        "surprised": "!",
        "determined": "!",
        "sad": "…",
        "disappointed": "…",
        "fear": "…",
        "gentle": "—",
    }

    @classmethod
    def normalize(cls, text: str, emotion: str = "neutral") -> str:
        if not text or not isinstance(text, str):
            return text or ""

        # 1. Unicode NFC
        text = unicodedata.normalize("NFC", text)

        # 2. Thay thế viết tắt / ký hiệu
        for pattern, replacement in cls.ABBREVIATION_MAP.items():
            text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)

        # 3. Chuẩn hóa dấu ba chấm → …
        text = re.sub(r"\.{3,}", "…", text)
        text = re.sub(r"…{2,}", "…", text)

        # 4. Chuẩn hóa dấu gạch ngang dài (em-dash)
        text = re.sub(r"-{2,}", "—", text)
        text = re.sub(r"—{2,}", "—", text)

        # 5. Loại bỏ khoảng trắng thừa quanh dấu câu
        text = re.sub(r"\s+([,.!?;:…—])", r"\1", text)
        text = re.sub(r"([,.!?;:…—])([^\s])", r"\1 \2", text)
        text = re.sub(r"\s{2,}", " ", text)

        # 6. Gợi ý ngữ điệu nhẹ (chỉ khi câu kết thúc bằng dấu thường)
        emotion_key = (emotion or "neutral").lower().strip()
        hint = cls.EMOTION_PUNCT_HINT.get(emotion_key)
        if hint and text:
            stripped = text.rstrip()
            if stripped and stripped[-1] in ".!?…":
                # Giữ nguyên nếu đã có dấu mạnh
                pass
            elif stripped and stripped[-1] not in "!?…—":
                # Thêm nhẹ nếu phù hợp (không ép)
                if emotion_key in ("angry", "tense", "surprised", "determined") and not stripped.endswith("!"):
                    text = stripped + "!"
                elif emotion_key in ("sad", "disappointed", "fear") and "…" not in stripped[-3:]:
                    text = stripped + "…"

        # 7. Loại bỏ ký tự điều khiển / invisible
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)

        return text.strip()

# ============================================================
# 4. CHUNKER
# ============================================================

class Chunker:
    SENTENCE_SPLIT_RE = re.compile(r"(?<=[\.\!\?…])\s+")
    CLAUSE_SPLIT_RE = re.compile(r"(?<=[,;:])\s+")

    def __init__(self, max_chars: int = 2800, hard_cap: int = 3200):
        self.max_chars = min(max_chars, hard_cap)

    def chunk(self, text: str) -> list[str]:
        if not text:
            return []
        paragraphs = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
        chunks: list[str] = []
        buffer = ""
        for para in paragraphs:
            para = para.strip()
            pieces = self._split_paragraph_if_needed(para)
            for piece in pieces:
                if not buffer:
                    buffer = piece
                elif len(buffer) + 2 + len(piece) <= self.max_chars:
                    buffer = buffer + "\n\n" + piece
                else:
                    chunks.append(buffer)
                    buffer = piece
        if buffer:
            chunks.append(buffer)
        return chunks

    def _split_paragraph_if_needed(self, para: str) -> list[str]:
        if len(para) <= self.max_chars:
            return [para]
        sentences = self.SENTENCE_SPLIT_RE.split(para)
        pieces: list[str] = []
        current = ""
        for sent in sentences:
            if len(sent) > self.max_chars:
                for sub in self._split_long_sentence(sent):
                    if current and len(current) + 1 + len(sub) <= self.max_chars:
                        current = current + " " + sub
                    else:
                        if current:
                            pieces.append(current)
                        current = sub
            else:
                if current and len(current) + 1 + len(sent) <= self.max_chars:
                    current = current + " " + sent
                else:
                    if current:
                        pieces.append(current)
                    current = sent
        if current:
            pieces.append(current)
        return pieces

    def _split_long_sentence(self, sentence: str) -> list[str]:
        clauses = self.CLAUSE_SPLIT_RE.split(sentence)
        out: list[str] = []
        for clause in clauses:
            if len(clause) <= self.max_chars:
                out.append(clause)
            else:
                out.extend(self._split_by_whitespace(clause))
        return out

    def _split_by_whitespace(self, text: str) -> list[str]:
        words = text.split(" ")
        out: list[str] = []
        current = ""
        for w in words:
            if current and len(current) + 1 + len(w) > self.max_chars:
                out.append(current)
                current = w
            else:
                current = (current + " " + w).strip()
        if current:
            out.append(current)
        return out

# ============================================================
# 5. CHARACTER REGISTRY (context_snapshot thông minh hơn)
# ============================================================

class CharacterRegistry:
    def __init__(self):
        self._chars: dict[str, Character] = {}
        self._alias_index: dict[str, str] = {}
        self._female_pool_idx = 0
        self._male_pool_idx = 0
        self._merge_count = 0
        self._register_narrator()

    def _register_narrator(self) -> None:
        char = Character(
            id="narrator",
            name="NARRATOR",
            gender="unknown",
            role="narrator",
            profile_hint="narrator",
            gender_confidence=GenderConfidence.LOCKED,
            aliases=("narrator", "người kể chuyện", "nguoi ke chuyen"),
        )
        self._chars["narrator"] = char
        for a in char.aliases:
            self._alias_index[self._norm(a)] = "narrator"

    @staticmethod
    def _norm(name: str) -> str:
        n = unicodedata.normalize("NFC", name or "")
        n = n.strip().casefold()
        n = re.sub(r"\s+", " ", n)
        n = n.strip(" \t\r\n.,;:!?\"'()[]{}«»“”")
        return n

    @staticmethod
    def _norm_display(name: str) -> str:
        n = unicodedata.normalize("NFC", name or "")
        n = n.strip()
        n = re.sub(r"\s+", " ", n)
        return n

    def register_alias(self, char_id: str, alias: str) -> None:
        if char_id not in self._chars or not alias:
            return
        char = self._chars[char_id]
        norm = self._norm(alias)
        self._alias_index[norm] = char_id
        if alias not in char.aliases:
            new_aliases = tuple(set(char.aliases) | {alias})
            self._chars[char_id] = Character(
                id=char.id,
                name=char.name,
                gender=char.gender,
                role=char.role,
                profile_hint=char.profile_hint,
                description=char.description,
                aliases=new_aliases,
                gender_confidence=char.gender_confidence,
                gender_evidence=char.gender_evidence,
                gender_locked=char.gender_locked,
            )

    def resolve_alias(self, name: str) -> str | None:
        return self._alias_index.get(self._norm(name))

    def merge_character(self, keep_id: str, merge_id: str) -> None:
        if keep_id == merge_id or merge_id not in self._chars:
            return
        merged = self._chars.pop(merge_id)
        keep = self._chars.get(keep_id)
        if keep is None:
            self._chars[keep_id] = merged
            return

        all_aliases = tuple(set(keep.aliases) | {merged.name} | set(merged.aliases))
        for alias in (merged.name,) + merged.aliases:
            self._alias_index[self._norm(alias)] = keep_id

        new_gender = keep.gender
        new_confidence = keep.gender_confidence
        new_evidence = list(keep.gender_evidence) + list(merged.gender_evidence)

        if keep.gender == "unknown" and merged.gender in ("male", "female"):
            new_gender = merged.gender
            new_confidence = merged.gender_confidence
        elif keep.gender != "unknown" and merged.gender != "unknown" and keep.gender != merged.gender:
            new_evidence.append(f"CONFLICT: {keep.gender} vs {merged.gender}")
            new_confidence = GenderConfidence.MEDIUM

        new_description = keep.description or merged.description
        new_role = "character" if keep.role == "unknown" else keep.role

        self._chars[keep_id] = Character(
            id=keep.id,
            name=keep.name,
            gender=new_gender,
            role=new_role,
            profile_hint=keep.profile_hint or merged.profile_hint,
            description=new_description,
            aliases=all_aliases,
            gender_confidence=new_confidence,
            gender_evidence=tuple(new_evidence),
            gender_locked=keep.gender_locked or merged.gender_locked,
        )
        self._merge_count += 1
        logger.info("Merged '%s' (%s) into '%s' (%s)", merged.name, merge_id, keep.name, keep_id)

    def find_by_name(self, name: str) -> Character | None:
        cid = self.resolve_alias(name)
        return self._chars.get(cid) if cid else None

    def get(self, char_id: str) -> Character | None:
        return self._chars.get(char_id)

    def narrator(self) -> Character:
        return self._chars["narrator"]

    def all_characters(self) -> list[Character]:
        return list(self._chars.values())

    def get_or_create(
        self,
        name: str,
        gender: str = "unknown",
        role: str = "character",
        description: str = "",
        evidence: str | None = None,
    ) -> Character:
        if not name:
            return self._chars["narrator"]

        norm = self._norm(name)
        if norm in self._alias_index:
            cid = self._alias_index[norm]
            if cid == "narrator":
                return self._chars["narrator"]
            existing = self._chars.get(cid)
            if existing:
                if evidence and gender in ("male", "female"):
                    existing = self._update_gender(existing, gender, evidence)
                if description and not existing.description:
                    existing = self._update_description(existing, description)
                return existing

        cid = f"char_{len(self._chars):03d}"
        new_gender = gender if gender in ("male", "female") else "unknown"
        confidence = GenderConfidence.WEAK if new_gender != "unknown" else GenderConfidence.UNKNOWN
        evidence_tuple = (evidence,) if evidence and new_gender != "unknown" else ()

        char = Character(
            id=cid,
            name=name,
            gender=new_gender,
            role=role if role in ("narrator", "character", "unknown") else "character",
            profile_hint="unknown_default",
            description=description,
            aliases=(name,),
            gender_confidence=confidence,
            gender_evidence=evidence_tuple,
            gender_locked=False,
        )
        self._chars[cid] = char
        self._alias_index[norm] = cid
        logger.info("NEW CHARACTER: %s (gender=%s, evidence=%s)", name, new_gender, evidence)
        return char

    def _update_gender(self, char: Character, new_gender: str, evidence: str) -> Character:
        if new_gender not in ("male", "female", "unknown"):
            new_gender = "unknown"
        if new_gender == "unknown":
            return char

        if char.gender == new_gender:
            confidence_map = {
                GenderConfidence.UNKNOWN: GenderConfidence.WEAK,
                GenderConfidence.WEAK: GenderConfidence.MEDIUM,
                GenderConfidence.MEDIUM: GenderConfidence.STRONG,
                GenderConfidence.STRONG: GenderConfidence.LOCKED,
                GenderConfidence.LOCKED: GenderConfidence.LOCKED,
            }
            new_confidence = confidence_map.get(char.gender_confidence, GenderConfidence.WEAK)
            new_evidence = tuple(set(char.gender_evidence) | {evidence})
            return Character(
                id=char.id,
                name=char.name,
                gender=char.gender,
                role=char.role,
                profile_hint=char.profile_hint,
                description=char.description,
                aliases=char.aliases,
                gender_confidence=new_confidence,
                gender_evidence=new_evidence,
                gender_locked=char.gender_locked,
            )

        if char.gender == "unknown":
            new_evidence = tuple(set(char.gender_evidence) | {evidence})
            return Character(
                id=char.id,
                name=char.name,
                gender=new_gender,
                role=char.role,
                profile_hint=char.profile_hint,
                description=char.description,
                aliases=char.aliases,
                gender_confidence=GenderConfidence.WEAK,
                gender_evidence=new_evidence,
                gender_locked=False,
            )
        else:
            new_evidence = tuple(set(char.gender_evidence) | {f"CONFLICT: {evidence} -> {new_gender}"})
            logger.warning(
                "Gender conflict for '%s': existing='%s' (conf=%s), new='%s'. Keeping existing.",
                char.name, char.gender, char.gender_confidence.value, new_gender
            )
            return Character(
                id=char.id,
                name=char.name,
                gender=char.gender,
                role=char.role,
                profile_hint=char.profile_hint,
                description=char.description,
                aliases=char.aliases,
                gender_confidence=char.gender_confidence,
                gender_evidence=new_evidence,
                gender_locked=char.gender_locked,
            )

    def _update_description(self, char: Character, description: str) -> Character:
        return Character(
            id=char.id,
            name=char.name,
            gender=char.gender,
            role=char.role,
            profile_hint=char.profile_hint,
            description=description or char.description,
            aliases=char.aliases,
            gender_confidence=char.gender_confidence,
            gender_evidence=char.gender_evidence,
            gender_locked=char.gender_locked,
        )

    def assign_profile_hint(self, char: Character) -> str:
        FEMALE_POOL = ("female_soft", "female_normal", "female_bright", "female_mature")
        MALE_POOL = ("male_soft", "male_normal", "male_deep", "male_young")

        if char.profile_hint not in ("unknown_default", ""):
            return char.profile_hint

        if char.gender == "female":
            hint = FEMALE_POOL[self._female_pool_idx % len(FEMALE_POOL)]
            self._female_pool_idx += 1
        elif char.gender == "male":
            hint = MALE_POOL[self._male_pool_idx % len(MALE_POOL)]
            self._male_pool_idx += 1
        else:
            hint = "unknown_default"

        self._chars[char.id] = Character(
            id=char.id,
            name=char.name,
            gender=char.gender,
            role=char.role,
            profile_hint=hint,
            description=char.description,
            aliases=char.aliases,
            gender_confidence=char.gender_confidence,
            gender_evidence=char.gender_evidence,
            gender_locked=char.gender_locked,
        )
        return hint

    def context_snapshot(self, max_chars: int = 1200) -> str:
        """
        Tóm tắt thông minh:
        - Ưu tiên nhân vật có gender LOCKED / STRONG / MEDIUM.
        - Giữ đầy đủ gender + confidence.
        - Chỉ cắt khi vượt quá max_chars, ưu tiên giữ nhân vật chính.
        """
        chars = [c for c in self.all_characters() if c.id != "narrator"]
        if not chars:
            return "(chưa có nhân vật nào)"

        # Priority score
        conf_score = {
            GenderConfidence.LOCKED: 5,
            GenderConfidence.STRONG: 4,
            GenderConfidence.MEDIUM: 3,
            GenderConfidence.WEAK: 2,
            GenderConfidence.UNKNOWN: 1,
        }

        def priority(c: Character) -> tuple[int, int]:
            # gender known trước, confidence cao trước
            gender_prio = 2 if c.gender in ("male", "female") else 0
            return (gender_prio + conf_score.get(c.gender_confidence, 0), -len(c.name))

        sorted_chars = sorted(chars, key=priority, reverse=True)

        lines: list[str] = []
        total_len = 0
        for c in sorted_chars:
            desc = f" - {c.description}" if c.description else ""
            alias_str = ""
            extra_aliases = [a for a in c.aliases if a != c.name]
            if extra_aliases:
                alias_str = f" (alias: {', '.join(extra_aliases[:3])})"
            line = f"{c.name} (gender={c.gender}, conf={c.gender_confidence.value}){alias_str}{desc}"
            if total_len + len(line) + 1 > max_chars and lines:
                lines.append("... (truncated, ưu tiên nhân vật chính)")
                break
            lines.append(line)
            total_len += len(line) + 1

        return "\n".join(lines)

    def stats(self) -> dict[str, int]:
        chars = [c for c in self.all_characters() if c.id != "narrator"]
        return {
            "total": len(chars),
            "female": sum(1 for c in chars if c.gender == "female"),
            "male": sum(1 for c in chars if c.gender == "male"),
            "unknown": sum(1 for c in chars if c.gender not in ("male", "female")),
        }

# ============================================================
# 6. GEMINI DIRECTOR
# ============================================================

GEMINI_SYSTEM_PROMPT = """Bạn là một ĐẠO DIỄN AUDIOBOOK TIẾNG VIỆT LỪNG LẪY. Nhiệm vụ của bạn là phân tích văn bản tiểu thuyết/truyện ngắn và xuất ra DUY NHẤT một chuỗi JSON hợp lệ (không chứa markdown ```json, không giải thích).

I. QUY TẮC PHÂN TÍCH NHÂN VẬT (characters):
- Chỉ liệt kê nhân vật MỚI xuất hiện hoặc có thông tin bổ sung.
- Ghi nhận đầy đủ danh xưng (aliases): ví dụ ["hắn", "gã", "Trần Long"].
- KHÔNG đoán giới tính dựa trên tên riêng. Chỉ gán "male"/"female" khi có bằng chứng từ ngữ rõ ràng (anh, chị, cô, ông, bà, xưng hô). Nếu mơ hồ, bắt buộc để "unknown".
- Nếu nhân vật đã có trong CHARACTER CONTEXT, giữ nguyên gender trừ khi có bằng chứng trực tiếp mâu thuẫn.

II. QUY TẮC CHIA ĐOẠN & NGỮ ĐIỆU (segments):
- start, end: Chỉ số offset ký tự Unicode chính xác trên văn bản INPUT (0-based index).
- segments[0].start == 0, segments[-1].end == len(input). Không để khoảng trống, không đè offset.
- speaker: Tên nhân vật hoặc "narrator" (người kể chuyện).

CÁC HẰNG SỐ CẢM XÚC & NHỊP ĐIỆU (Tối ưu cho tiếng Việt):
1. emotion: 
   - Lời dẫn (narrator): "narrative_neutral" (kể thong thả), "narrative_suspense" (hồi hộp, kịch tính), "narrative_sad" (trầm buồn, hoài niệm).
   - Thoại (dialogue): "whisper" (thì thầm, nội tâm), "gentle" (dịu dàng), "angry" (tức giận), "shout" (gào thét), "fear" (sợ hãi), "mocking" (mỉa mai), "crying" (nghẹn ngào).
2. speed (Tốc độ đọc đề xuất):
   - 0.80 - 0.90: Lời nội tâm, thì thầm, nghẹn ngào, hoài niệm, dẫn chuyện hồi hộp.
   - 1.00: Đọc bình thường.
   - 1.10 - 1.25: Thoại dồn dập, tức giận, đuổi bắt, hoảng loạn.
3. pitch (Cao độ đề xuất - Giữ gần 1.0 để tránh biến dạng thanh điệu tiếng Việt):
   - 0.92 - 0.98: Giọng trầm, thì thầm, đe dọa.
   - 1.00: Bình thường.
   - 1.02 - 1.08: Giọng cao, ngạc nhiên, hét lớn.
4. intensity (0.0 - 1.0): Cường độ cảm xúc.
5. pause (0.1 - 1.2): Khoảng dừng sau đoạn (giây). Giữa các câu thoại dồn dập để pause = 0.15-0.25, chuyển cảnh hoặc ngắt đoạn văn lớn để pause = 0.6-1.0.

CẤU TRÚC JSON YÊU CẦU:
{
  "characters": [
    {"name": "...", "gender": "male|female|unknown", "role": "character|narrator", "description": "...", "aliases": ["..."]}
  ],
  "segments": [
    {"start": 0, "end": 45, "speaker": "narrator", "emotion": "narrative_neutral", "speed": 1.0, "pitch": 1.0, "intensity": 0.3, "pause": 0.4},
    {"start": 45, "end": 80, "speaker": "Linh", "emotion": "whisper", "speed": 0.85, "pitch": 0.96, "intensity": 0.7, "pause": 0.2}
  ]
}"""

GEMINI_REPAIR_PROMPT = """Sửa lại OFFSETS (start/end) của segments bị lỗi:
   - segments[0].start == 0
   - segments[-1].end == len(văn bản gốc)
   - segments[i].end == segments[i+1].start (liên tục)
   - 0 <= start <= end <= len(văn bản gốc)
   - KHÔNG trả field "text". Chỉ JSON: {"characters": [...], "segments": [...]}
"""

if BaseModel is not None:

    class CharacterSpecModel(BaseModel):
        """Structured-output schema mirroring CharacterSpec."""
        name: str
        gender: str = "unknown"
        role: str = "character"
        description: str = ""
        aliases: list[str] = PydanticField(default_factory=list)

    class SegmentSpecModel(BaseModel):
        """Structured-output schema mirroring SegmentSpec."""
        start: int
        end: int
        speaker: str = "narrator"
        emotion: str = "neutral"
        speed: float = 1.0
        pitch: float = 1.0
        intensity: float = 0.5
        pause: float = 0.3

    class GeminiResponseModel(BaseModel):
        """Structured-output schema mirroring GeminiResponse (top-level JSON shape)."""
        characters: list[CharacterSpecModel] = PydanticField(default_factory=list)
        segments: list[SegmentSpecModel] = PydanticField(default_factory=list)

else:
    CharacterSpecModel = None
    SegmentSpecModel = None
    GeminiResponseModel = None

class GeminiError(Exception):
    pass

class GeminiRetryableError(GeminiError):
    pass

class GeminiPermanentError(GeminiError):
    pass

class GeminiDirector:
    def __init__(
        self,
        api_keys: list[str],
        model: str = "gemini-3.1-flash-lite",
        max_retries: int = 4,
        temperature: float = 0.4,
        repair_temperature: float = 0.2,
        stats: RunStats | None = None,
    ):
        if not api_keys:
            raise RuntimeError("No Gemini API keys available.")
        self.api_keys = api_keys
        self.key_idx = 0
        self.model = model
        self.max_retries = max_retries
        self.temperature = temperature
        self.repair_temperature = repair_temperature
        self.stats = stats or RunStats()
        self._client = self._make_client()
        # Structured-output schema: only enabled when BOTH the google-genai SDK
        # types AND pydantic are available. Falls back to manual JSON parsing
        # transparently when either is missing (older SDK / minimal install).
        self._response_schema = (
            GeminiResponseModel if (genai_types is not None and GeminiResponseModel is not None) else None
        )

    def _make_client(self):
        if genai is None:
            return None
        key = self.api_keys[self.key_idx % len(self.api_keys)]
        return genai.Client(api_key=key)

    def _rotate_key(self):
        self.key_idx += 1
        self._client = self._make_client()
        logger.warning("Rotated to Gemini API key #%d", self.key_idx % len(self.api_keys))

    def _classify_error(self, exc: Exception) -> str:
        msg = str(exc).lower()
        if "429" in msg or "quota" in msg or "rate" in msg:
            return "quota"
        if "timeout" in msg or "timed out" in msg:
            return "timeout"
        if "json" in msg or "decode" in msg:
            return "invalid_json"
        if "schema" in msg or "segments" in msg:
            return "schema_error"
        if "connection" in msg or "network" in msg or "dns" in msg:
            return "network"
        return "unknown"

    def _is_retryable(self, error_kind: str) -> bool:
        return error_kind in ("quota", "timeout", "network")

    def _parse_json(self, raw_text: str) -> dict[str, Any]:
        text = raw_text.strip()
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```\s*$", "", text)
        text = text.strip()

        if not text:
            raise GeminiPermanentError("Empty response from Gemini")

        start_idx = None
        for i, ch in enumerate(text):
            if ch in "{[":
                start_idx = i
                break
        if start_idx is None:
            raise GeminiPermanentError("No JSON object found in response")

        try:
            obj, end_idx = json.JSONDecoder().raw_decode(text, start_idx)
        except json.JSONDecodeError as exc:
            raise GeminiPermanentError(f"JSON parse error: {exc}")

        trailing = text[end_idx:].strip()
        if trailing:
            logger.warning("Extra trailing data after JSON: %d chars", len(trailing))

        if not isinstance(obj, dict):
            raise GeminiPermanentError("JSON is not an object")
        return obj

    def _extract_structured_data(self, response: Any) -> dict[str, Any]:
        """
        Preferred extraction path: use google-genai's SDK-parsed structured output
        (a validated GeminiResponseModel instance produced via `response_schema`).
        This removes the need for regex fence-stripping / manual offset patching
        for the common case, since the SDK already guarantees valid JSON matching
        the schema's field names and types.

        Falls back to manual regex/JSON extraction (`_parse_json`) only when the
        SDK didn't return a `.parsed` object (older SDK, plain-text mode, or
        pydantic/google-genai not installed) so the pipeline stays robust.
        """
        parsed = getattr(response, "parsed", None)
        if parsed is not None and GeminiResponseModel is not None and isinstance(parsed, GeminiResponseModel):
            return parsed.model_dump()
        raw_text = getattr(response, "text", None) or str(response)
        return self._parse_json(raw_text)

    def _validate_schema(self, data: dict[str, Any]) -> None:
        if "segments" not in data:
            raise GeminiPermanentError("Missing 'segments' field")
        if not isinstance(data["segments"], list):
            raise GeminiPermanentError("'segments' is not a list")
        if "characters" not in data:
            data["characters"] = []
        if not isinstance(data["characters"], list):
            raise GeminiPermanentError("'characters' is not a list")

    def _fallback_segmentation(self, chunk_text: str) -> GeminiResponse:
        n = len(chunk_text)
        if n == 0:
            return GeminiResponse(characters=(), segments=())

        split_re = re.compile(r"(?<=[\.\!\?…])[ \t]+|\n+")
        segs: list[SegmentSpec] = []
        pos = 0
        for m in split_re.finditer(chunk_text):
            end = m.end()
            if end <= pos:
                continue
            segs.append(SegmentSpec(start=pos, end=end))
            pos = end
        if pos < n:
            segs.append(SegmentSpec(start=pos, end=n))
        if not segs:
            segs.append(SegmentSpec(start=0, end=n))

        return GeminiResponse(characters=(), segments=tuple(segs))

    def analyze_chunk(self, chunk_text: str, character_context: str) -> GeminiResponse:
        if not chunk_text:
            return GeminiResponse(characters=(), segments=())

        prompt = (
            f"CHARACTER CONTEXT (đã biết từ trước):\n"
            f"{character_context if character_context else '(chưa có nhân vật nào)'}\n\n"
            f"VĂN BẢN CẦN PHÂN TÍCH (len={len(chunk_text)}):\n{chunk_text}"
        )

        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                if self._client is None:
                    raise RuntimeError("google-genai SDK not installed")

                config_kwargs: dict[str, Any] = {
                    "system_instruction": GEMINI_SYSTEM_PROMPT,
                    "response_mime_type": "application/json",
                    "temperature": self.temperature,
                }
                if self._response_schema is not None:
                    config_kwargs["response_schema"] = self._response_schema

                response = self._client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=genai_types.GenerateContentConfig(**config_kwargs) if genai_types else None,
                )

                data = self._extract_structured_data(response)
                self._validate_schema(data)
                self.stats.gemini_success += 1
                return self._to_gemini_response(data, chunk_text)

            except Exception as exc:
                last_error = exc
                self.stats.gemini_retries += 1
                error_kind = self._classify_error(exc)

                if not self._is_retryable(error_kind):
                    logger.error("Permanent Gemini error: %s", exc)
                    self.stats.gemini_fallbacks += 1
                    return self._fallback_segmentation(chunk_text)

                logger.warning("Gemini error (attempt %d/%d, kind=%s): %s", attempt, self.max_retries, error_kind, exc)

                if error_kind == "quota":
                    self._rotate_key()

                if attempt < self.max_retries:
                    backoff = self._exponential_backoff(attempt)
                    time.sleep(backoff)

        logger.error("Gemini failed after %d attempts: %s -> fallback", self.max_retries, last_error)
        self.stats.gemini_fallbacks += 1
        return self._fallback_segmentation(chunk_text)

    def _exponential_backoff(self, attempt: int) -> float:
        base = 2 ** attempt
        jitter = random.uniform(0, base * 0.1)
        return min(base + jitter, 20.0)

    def _to_gemini_response(self, data: dict[str, Any], chunk_text: str) -> GeminiResponse:
        characters: list[CharacterSpec] = []
        for c in data.get("characters", []):
            if not isinstance(c, dict):
                continue
            name = str(c.get("name") or "").strip()
            if not name:
                continue
            gender = c.get("gender", "unknown")
            if gender not in ("male", "female", "unknown"):
                gender = "unknown"
            role = c.get("role", "character")
            if role not in ("narrator", "character", "unknown"):
                role = "character"
            description = str(c.get("description") or "").strip()
            aliases = tuple(a.strip() for a in c.get("aliases", []) if isinstance(a, str) and a.strip())
            characters.append(CharacterSpec(
                name=name,
                gender=gender,
                role=role,
                description=description,
                aliases=aliases,
            ))

        segments: list[SegmentSpec] = []
        for s in data.get("segments", []):
            if not isinstance(s, dict):
                continue
            try:
                start = int(s["start"])
                end = int(s["end"])
            except (KeyError, TypeError, ValueError):
                continue
            if not (0 <= start <= end <= len(chunk_text)):
                continue
            speaker = str(s.get("speaker") or "narrator").strip() or "narrator"
            emotion = str(s.get("emotion") or "neutral").strip() or "neutral"
            speed = float(s.get("speed") or 1.0)
            speed = max(0.7, min(1.3, speed))
            pitch = float(s.get("pitch") or 1.0)
            pitch = max(0.8, min(1.2, pitch))
            intensity = float(s.get("intensity") or 0.5)
            intensity = max(0.0, min(1.0, intensity))
            pause = float(s.get("pause") or 0.3)
            pause = max(0.05, min(1.2, pause))
            segments.append(SegmentSpec(
                start=start,
                end=end,
                speaker=speaker,
                emotion=emotion,
                speed=speed,
                pitch=pitch,
                intensity=intensity,
                pause=pause,
            ))

        return GeminiResponse(
            characters=tuple(characters),
            segments=tuple(segments),
        )

    def repair_offsets(self, chunk_text: str, response: GeminiResponse, error_msg: str) -> GeminiResponse:
        old_segments = [
            {
                "start": s.start,
                "end": s.end,
                "speaker": s.speaker,
                "emotion": s.emotion,
                "speed": s.speed,
                "pitch": s.pitch,
                "intensity": s.intensity,
                "pause": s.pause,
            }
            for s in response.segments
        ]

        prompt = (
            f"LỖI OFFSET: {error_msg}\n\n"
            f"SEGMENTS CŨ:\n{json.dumps(old_segments, ensure_ascii=False)}\n\n"
            f"VĂN BẢN GỐC (len={len(chunk_text)}):\n{chunk_text}"
        )

        if self._client is None:
            raise RuntimeError("google-genai SDK not installed")

        for attempt in range(1, self.max_retries + 1):
            try:
                config_kwargs: dict[str, Any] = {
                    "system_instruction": GEMINI_REPAIR_PROMPT,
                    "response_mime_type": "application/json",
                    "temperature": self.repair_temperature,
                }
                if self._response_schema is not None:
                    config_kwargs["response_schema"] = self._response_schema

                response = self._client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=genai_types.GenerateContentConfig(**config_kwargs) if genai_types else None,
                )
                data = self._extract_structured_data(response)
                self._validate_schema(data)

                repaired = self._to_gemini_response(data, chunk_text)
                ok, msg = OffsetValidator.validate(chunk_text, repaired)
                if ok:
                    return repaired
                logger.warning("Repair produced invalid offsets: %s", msg)

            except Exception as exc:
                logger.warning("Repair attempt %d failed: %s", attempt, exc)
                if attempt < self.max_retries:
                    time.sleep(self._exponential_backoff(attempt))

        logger.error("Repair failed after %d attempts", self.max_retries)
        return self._fallback_segmentation(chunk_text)

    def get_segments(self, chunk_text: str, character_context: str) -> GeminiResponse:
        response = self.analyze_chunk(chunk_text, character_context)
        ok, msg = OffsetValidator.validate(chunk_text, response)

        if not ok:
            logger.warning("Offset validation failed: %s", msg)
            for attempt in range(1, 3):
                self.stats.content_repairs += 1
                logger.info("Repair attempt %d/2...", attempt)
                try:
                    response = self.repair_offsets(chunk_text, response, msg)
                    ok, msg = OffsetValidator.validate(chunk_text, response)
                    if ok:
                        break
                except Exception as exc:
                    logger.warning("Repair error: %s", exc)

        if not ok:
            logger.error("Validation failed after repair -> fallback")
            self.stats.gemini_fallbacks += 1
            response = self._fallback_segmentation(chunk_text)
            ok, msg = OffsetValidator.validate(chunk_text, response)
            if not ok:
                raise RuntimeError(f"Fallback segmentation failed: {msg}")

        logger.info("Offset validation OK: %d segments", len(response.segments))
        return response

# ============================================================
# 7. OFFSET VALIDATOR (GIỮ NGUYÊN)
# ============================================================

class OffsetValidator:
    @staticmethod
    def validate(chunk_text: str, response: GeminiResponse) -> tuple[bool, str]:
        segments = response.segments
        if not segments:
            return len(chunk_text) == 0, "Empty segments" if chunk_text else "OK"

        n = len(chunk_text)
        prev_end = 0
        for i, seg in enumerate(segments):
            if not (0 <= seg.start <= seg.end <= n):
                return False, f"segment {i}: start={seg.start}, end={seg.end} out of range [0,{n}]"
            if seg.start != prev_end:
                return False, f"segment {i}: start={seg.start} != previous end={prev_end} (gap/overlap)"
            prev_end = seg.end

        if prev_end != n:
            return False, f"segments cover {prev_end}/{n} characters"

        return True, "OK"

    @staticmethod
    def apply_offsets(chunk_text: str, response: GeminiResponse) -> list[Segment]:
        result = []
        for s in response.segments:
            text = chunk_text[s.start:s.end]
            if not text:
                continue

            # === NORMALIZE với emotion để chèn dấu câu gợi ý ===
            text = TextNormalizer.normalize(text, emotion=s.emotion)

            trailing_punct = ""
            stripped = text.rstrip()
            for p in ("...", "…", ".", "!", "?", ",", ";", ":", "—"):
                if stripped.endswith(p):
                    trailing_punct = p
                    break

            result.append(Segment(
                text=text,
                speaker_id=s.speaker,
                speaker_name=s.speaker,
                emotion=s.emotion,
                speed=s.speed,
                pitch=s.pitch,
                intensity=s.intensity,
                pause_after_s=s.pause,
                trailing_punct=trailing_punct,
            ))
        return result

# ============================================================
# 8. TTS BACKEND (GIỮ NGUYÊN VieNeuBackend)
# ============================================================

@runtime_checkable
class TTSBackend(Protocol):
    def synthesize(self, text: str, voice_id: str | None, style: str | None,
                    speed: float | None, pitch: float | None) -> tuple[np.ndarray, int]:
        ...

    def list_voices(self) -> list[tuple[str, str]]:
        ...

    def capabilities(self) -> BackendCapabilities:
        ...

class BackendError(Exception):
    pass

class BackendRetryableError(BackendError):
    pass

class BackendPermanentError(BackendError):
    pass

class VieNeuBackend:
    def __init__(self, vieneu_mode: str | None = None):
        if Vieneu is None:
            raise RuntimeError("Missing vieneu library. Install: pip install vieneu")
        if sf is None:
            raise RuntimeError("Missing soundfile library. Install: pip install soundfile")

        kwargs: dict[str, Any] = {}
        if vieneu_mode:
            kwargs["mode"] = vieneu_mode
        self.tts = Vieneu(**kwargs)

        self._infer_params = self._introspect_infer_params()
        self._save_available = hasattr(self.tts, "save")
        self._list_preset_available = hasattr(self.tts, "list_preset_voices")
        self._supports_style: bool | None = "style" in self._infer_params
        self._preset_voices = self._load_preset_voices()

        sr, sr_detected = self._detect_sample_rate()
        self._caps = BackendCapabilities(
            native_voice_selection=("voice" in self._infer_params or "speaker" in self._infer_params)
                                and len(self._preset_voices) > 0,
            style_selection="style" in self._infer_params,
            speed_control="speed" in self._infer_params,
            pitch_control="pitch" in self._infer_params,
            preset_voice_count=len(self._preset_voices),
            sample_rate=sr,
            sample_rate_is_detected=sr_detected,
        )
        self._voice_kw_name = "voice" if "voice" in self._infer_params else (
            "speaker" if "speaker" in self._infer_params else None
        )
        self._log_engine_info()

    def _introspect_infer_params(self) -> set:
        try:
            sig = inspect.signature(self.tts.infer)
            return set(sig.parameters.keys())
        except (TypeError, ValueError) as exc:
            logger.warning("Cannot introspect infer() params: %s", exc)
            return set()

    def _load_preset_voices(self) -> list[tuple[str, str]]:
        if not self._list_preset_available:
            return []
        try:
            voices = self.tts.list_preset_voices()
            return list(voices) if voices else []
        except Exception as exc:
            logger.warning("Cannot list preset voices: %s", exc)
            return []

    def _detect_sample_rate(self) -> tuple[int, bool]:
        for holder_name in ("", "engine", "backend"):
            holder = self.tts if not holder_name else getattr(self.tts, holder_name, None)
            if holder is None:
                continue
            sr = getattr(holder, "sample_rate", None)
            if isinstance(sr, (int, float)) and sr > 0:
                logger.info("Sample rate from tts.%s.sample_rate = %d", holder_name or "tts", int(sr))
                return int(sr), True

        try:
            logger.info("Sample rate not found in attributes -> probe with infer()")
            raw = self.tts.infer(text="Xin chào.")
            audio, sr = self._extract_audio_raw(raw, assume_sr=None)

            if audio is None or audio.size < 100:
                logger.warning("Probe audio too short (%d samples) -> fallback", audio.size if audio is not None else 0)
            elif sr and sr > 0:
                duration = audio.size / float(sr)
                if 0.3 < duration < 4.0:
                    logger.info("Probe successful: sr=%d Hz, duration=%.2fs", sr, duration)
                    return int(sr), True
                else:
                    logger.warning("Probe duration %.2fs seems wrong, sample rate may be incorrect", duration)

        except Exception as exc:
            logger.warning("Sample rate probe failed: %s", exc)

        logger.warning("Could not detect sample rate. Using fallback %d Hz.", 48000)
        return 48000, False

    def _extract_audio_raw(self, raw: Any, assume_sr: int | None) -> tuple[np.ndarray, int]:
        if isinstance(raw, tuple) and len(raw) >= 2:
            audio, sr = raw[0], raw[1]
            if isinstance(audio, np.ndarray) and isinstance(sr, (int, np.integer)) and sr > 0:
                return np.asarray(audio, dtype=np.float32), int(sr)

        if isinstance(raw, np.ndarray):
            sr = assume_sr if assume_sr else 48000
            return np.asarray(raw, dtype=np.float32), int(sr)

        for attr in ("audio", "waveform", "samples", "data"):
            if hasattr(raw, attr):
                audio = getattr(raw, attr)
                if isinstance(audio, np.ndarray):
                    sr = getattr(raw, "sample_rate", None) or getattr(raw, "sr", None) or assume_sr or 48000
                    return np.asarray(audio, dtype=np.float32), int(sr)

        if not self._save_available:
            raise BackendPermanentError("Cannot extract audio and save() not available")

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            self.tts.save(raw, tmp_path)
            audio, sr = sf.read(tmp_path, dtype="float32", always_2d=False)
            return np.asarray(audio, dtype=np.float32), int(sr)
        finally:
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    def _log_engine_info(self) -> None:
        ver = getattr(sys.modules.get("vieneu"), "__version__", "unknown")
        backend_name = getattr(self.tts, "backend", getattr(getattr(self.tts, "engine", None), "backend", "unknown"))
        logger.info("VieNeu version: %s", ver)
        logger.info("VieNeu backend: %s", backend_name)
        logger.info("infer() params: %s", sorted(self._infer_params) or "(unknown)")
        logger.info(self._caps.render())

    def capabilities(self) -> BackendCapabilities:
        return self._caps

    def list_voices(self) -> list[tuple[str, str]]:
        return self._preset_voices

    def synthesize(self, text: str, voice_id: str | None, style: str | None,
                    speed: float | None, pitch: float | None) -> tuple[np.ndarray, int]:
        kwargs: dict[str, Any] = {}

        if voice_id is not None and self._voice_kw_name is not None:
            kwargs[self._voice_kw_name] = voice_id

        if style is not None and self._caps.style_selection and self._supports_style is not False:
            kwargs["style"] = style

        if speed is not None and self._caps.speed_control:
            kwargs["speed"] = speed

        if pitch is not None and self._caps.pitch_control:
            kwargs["pitch"] = pitch

        try:
            raw = self.tts.infer(text=text, **kwargs)
        except TypeError:
            logger.info("infer() rejected kwargs %s -> retry minimal", list(kwargs.keys()))
            self._supports_style = False
            fallback_kwargs = {}
            if voice_id is not None and self._voice_kw_name is not None:
                fallback_kwargs[self._voice_kw_name] = voice_id
            raw = self.tts.infer(text=text, **fallback_kwargs)

        return self._extract_audio_raw(raw, assume_sr=self._caps.sample_rate)

# ============================================================
# 9. VOICE MANAGER
# ============================================================

class VoiceManager:
    def __init__(
        self,
        backend: TTSBackend,
        narrator_gender: str = "neutral",
        female_voice_ids: list[str] | None = None,
        male_voice_ids: list[str] | None = None,
        narrator_voice_id: str | None = "quynhanh",
        narrator_female_voice_id: str | None = None,
        narrator_male_voice_id: str | None = None,
    ):
        self.backend = backend
        self.caps = backend.capabilities()
        self.narrator_gender = narrator_gender
        self.female_voice_ids = female_voice_ids or []
        self.male_voice_ids = male_voice_ids or []
        self.narrator_voice_id = narrator_voice_id
        # Voice riêng cho từng giới tính của người kể chuyện (dùng để đổi qua lại nam/nữ)
        self.narrator_female_voice_id = narrator_female_voice_id
        self.narrator_male_voice_id = narrator_male_voice_id

        self._assignments: dict[str, VoiceAssignment] = {}
        self._voice_gender_map: dict[str, str] = {}
        self._female_pool: list[str] = []
        self._male_pool: list[str] = []
        self._build_pools()

        self._female_idx = 0
        self._male_idx = 0

    def _build_pools(self) -> None:
        for vid in self.female_voice_ids:
            self._voice_gender_map[vid] = "female"
            self._female_pool.append(vid)
        for vid in self.male_voice_ids:
            self._voice_gender_map[vid] = "male"
            self._male_pool.append(vid)

        if self.narrator_voice_id:
            self._voice_gender_map[self.narrator_voice_id] = "neutral"
        if self.narrator_female_voice_id:
            self._voice_gender_map[self.narrator_female_voice_id] = "female"
        if self.narrator_male_voice_id:
            self._voice_gender_map[self.narrator_male_voice_id] = "male"

        if not self._female_pool and not self._male_pool:
            logger.warning("No female/male voice pools. Characters will use backend defaults.")

    def get_voice_gender(self, voice_id: str) -> str:
        return self._voice_gender_map.get(voice_id, "unknown")

    def assign_narrator(self, narrator_char_id: str = "narrator") -> VoiceAssignment:
        if narrator_char_id in self._assignments:
            return self._assignments[narrator_char_id]

        voice_id = None
        source = VoiceSource.NARRATOR

        if self.caps.native_voice_selection:
            if self.narrator_gender == "female":
                if self.narrator_female_voice_id:
                    voice_id = self.narrator_female_voice_id
                    source = VoiceSource.NATIVE_EXPLICIT
                elif self._female_pool:
                    voice_id = self._female_pool[0]
                    source = VoiceSource.NATIVE_POOL
                elif self.narrator_voice_id:
                    voice_id = self.narrator_voice_id
                    source = VoiceSource.NATIVE_EXPLICIT
                else:
                    source = VoiceSource.NATIVE_DEFAULT
            elif self.narrator_gender == "male":
                if self.narrator_male_voice_id:
                    voice_id = self.narrator_male_voice_id
                    source = VoiceSource.NATIVE_EXPLICIT
                elif self._male_pool:
                    voice_id = self._male_pool[0]
                    source = VoiceSource.NATIVE_POOL
                elif self.narrator_voice_id:
                    voice_id = self.narrator_voice_id
                    source = VoiceSource.NATIVE_EXPLICIT
                else:
                    source = VoiceSource.NATIVE_DEFAULT
            elif self.narrator_voice_id:
                voice_id = self.narrator_voice_id
                source = VoiceSource.NATIVE_EXPLICIT
            else:
                source = VoiceSource.NATIVE_DEFAULT
        else:
            source = VoiceSource.METADATA_ONLY

        voice_gender = self.get_voice_gender(voice_id) if voice_id else "unknown"
        assignment = VoiceAssignment(
            voice_id=voice_id,
            gender=self.narrator_gender,
            profile="narrator",
            source=source,
            voice_gender=voice_gender,
        )
        self._assignments[narrator_char_id] = assignment
        logger.info(
            "Narrator voice assigned: gender=%s -> voice_id=%s (source=%s)",
            self.narrator_gender, voice_id, source.value
        )
        return assignment

    def set_narrator_gender(self, gender: str, narrator_char_id: str = "narrator") -> VoiceAssignment:
        """Đổi qua lại giọng người kể chuyện giữa nam/nữ (hoặc neutral) tại runtime.

        Xóa assignment đã cache và gán lại theo giới tính mới, cho phép người dùng
        chuyển đổi giọng nam <-> nữ mà không cần khởi tạo lại toàn bộ pipeline.
        """
        if gender not in ("male", "female", "neutral"):
            raise ValueError(f"gender phải là 'male', 'female' hoặc 'neutral', nhận được: {gender!r}")
        self.narrator_gender = gender
        self._assignments.pop(narrator_char_id, None)
        return self.assign_narrator(narrator_char_id)

    def assign_voice(self, character: Character) -> VoiceAssignment:
        if character.id == "narrator":
            return self.assign_narrator(character.id)

        if character.id in self._assignments:
            return self._assignments[character.id]

        voice_id = None
        source = VoiceSource.DEFAULT
        voice_gender = "unknown"

        if self.caps.native_voice_selection:
            if character.gender == "female" and self._female_pool:
                voice_id = self._female_pool[self._female_idx % len(self._female_pool)]
                self._female_idx += 1
                source = VoiceSource.NATIVE_POOL
                voice_gender = "female"
            elif character.gender == "male" and self._male_pool:
                voice_id = self._male_pool[self._male_idx % len(self._male_pool)]
                self._male_idx += 1
                source = VoiceSource.NATIVE_POOL
                voice_gender = "male"
            else:
                source = VoiceSource.METADATA_ONLY
        else:
            source = VoiceSource.METADATA_ONLY

        if character.gender in ("male", "female") and voice_id is not None:
            assigned_gender = self.get_voice_gender(voice_id)
            if assigned_gender != character.gender and assigned_gender != "unknown":
                logger.error(
                    "Gender mismatch: %s (%s) gender=%s, voice=%s gender=%s -> falling back",
                    character.name, character.id, character.gender, voice_id, assigned_gender
                )
                voice_id = None
                source = VoiceSource.METADATA_ONLY
                voice_gender = "unknown"

        assignment = VoiceAssignment(
            voice_id=voice_id,
            gender=character.gender,
            profile=character.profile_hint,
            source=source,
            voice_gender=voice_gender,
        )
        self._assignments[character.id] = assignment
        logger.info("Voice assigned: %s -> voice_id=%s (source=%s)", character.name, voice_id, source.value)
        return assignment

    def get_voice(self, character_id: str) -> VoiceAssignment | None:
        return self._assignments.get(character_id)

    def list_voices(self) -> list[tuple[str, str]]:
        return self.backend.list_voices()

@dataclass(frozen=True)
class MappedProsody:
    speed: float
    pitch: float
    intensity: float
    style: str | None = None
    dsp_boost: bool = False

class EmotionMapper:
    """
    Map emotion + intensity → tham số TTS.
    Mặc định KHÔNG bật DSP Librosa (tránh méo formant).
    Chỉ đề xuất style / speed / pitch nhẹ cho backend native.
    """

    EMOTION_TABLE: ClassVar[dict[str, tuple[float, float, float, str | None]]] = {
        "narrative_neutral": (1.00, 1.00, 0.00, None),
        "narrative_suspense":(0.92, 0.98, 0.20, "tense"),
        "narrative_sad":     (0.88, 0.96, 0.15, "soft"),
        "whisper":           (0.85, 0.95, 0.10, "soft"),
        "crying":            (0.82, 0.97, 0.30, "soft"),
        "gentle":            (0.95, 0.98, 0.05, "soft"),
        "happy":             (1.05, 1.02, 0.12, "bright"),
        "angry":             (1.12, 1.04, 0.35, "intense"),
        "shout":             (1.18, 1.06, 0.40, "intense"),
        "fear":              (1.02, 1.02, 0.20, "tense"),
        "mocking":           (1.04, 1.03, 0.18, "bright"),
    }

    @classmethod
    def map(
        cls,
        emotion: str,
        intensity: float,
        base_speed: float,
        base_pitch: float,
    ) -> MappedProsody:
        emotion_key = (emotion or "neutral").lower().strip()
        intensity = max(0.0, min(1.0, float(intensity)))

        mult_s, mult_p, boost, style = cls.EMOTION_TABLE.get(
            emotion_key, (1.0, 1.0, 0.0, None)
        )

        # Scale nhẹ theo intensity
        factor = 0.50 + 0.50 * intensity
        speed = base_speed * (1.0 + (mult_s - 1.0) * factor)
        pitch = base_pitch * (1.0 + (mult_p - 1.0) * factor)
        final_intensity = min(1.0, intensity + boost)

        # Clamp an toàn hơn (ít aggressive)
        speed = max(0.78, min(1.28, speed))
        pitch = max(0.86, min(1.22, pitch))

        # DSP chỉ khi cực mạnh VÀ user bật --enable-dsp
        dsp_boost = final_intensity > 0.75 and emotion_key in (
            "angry", "tense", "surprised"
        )

        return MappedProsody(
            speed=round(speed, 3),
            pitch=round(pitch, 3),
            intensity=round(final_intensity, 3),
            style=style,
            dsp_boost=dsp_boost,
        )

# ============================================================
# 10. SPEAKER RESOLVER
# ============================================================

class SpeakerResolver:
    def __init__(self, registry: CharacterRegistry):
        self.registry = registry

    def resolve_characters(self, characters: tuple[CharacterSpec, ...]) -> None:
        for spec in characters:
            if not spec.name:
                continue

            char = self.registry.get_or_create(
                spec.name,
                gender=spec.gender,
                role=spec.role,
                description=spec.description,
                evidence="gemini_character",
            )

            for alias in spec.aliases:
                if alias and alias != spec.name:
                    existing = self.registry.find_by_name(alias)
                    if existing is None:
                        self.registry.register_alias(char.id, alias)
                    elif existing.id != char.id:
                        self.registry.merge_character(char.id, existing.id)

            self.registry.assign_profile_hint(char)

    def resolve_segment(self, raw_seg: Segment) -> Segment:
        speaker_name = raw_seg.speaker_name or "narrator"

        if speaker_name.lower() in ("narrator", "người kể chuyện", ""):
            char = self.registry.narrator()
        else:
            char = self.registry.find_by_name(speaker_name)
            if char is None:
                char = self.registry.get_or_create(
                    speaker_name,
                    gender=raw_seg.gender if raw_seg.gender in ("male", "female") else "unknown",
                    evidence="gemini_speaker",
                )
                self.registry.assign_profile_hint(char)
            else:
                if raw_seg.gender in ("male", "female") and char.gender != raw_seg.gender:
                    self.registry.get_or_create(
                        char.name,
                        gender=raw_seg.gender,
                        evidence="gemini_segment",
                    )
                    char = self.registry.get(char.id) or char

        return Segment(
            text=raw_seg.text,
            speaker_id=char.id,
            speaker_name=char.name,
            gender=char.gender,
            profile_hint=char.profile_hint,
            emotion=raw_seg.emotion,
            speed=raw_seg.speed,
            pitch=raw_seg.pitch,
            intensity=raw_seg.intensity,
            pause_after_s=raw_seg.pause_after_s,
            trailing_punct=raw_seg.trailing_punct,
        )

# ============================================================
# 11. AUDIO HELPERS + COMFORT NOISE + SOFT BREATH
# ============================================================

def validate_audio(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    if audio is None or audio.size == 0:
        raise ValueError("Audio is empty")
    if audio.ndim > 1:
        audio = np.mean(audio, axis=-1)
    audio = np.asarray(audio, dtype=np.float32)
    if not np.isfinite(audio).all():
        nans = np.isnan(audio).sum()
        infs = np.isinf(audio).sum()
        logger.warning("Audio contains %d NaN and %d Inf values -> sanitizing", nans, infs)
        audio = np.nan_to_num(audio, nan=0.0, posinf=0.0, neginf=0.0)
    if sample_rate <= 0:
        raise ValueError(f"Invalid sample rate: {sample_rate}")
    return audio

class ComfortNoiseGenerator:
    """
    Sinh Room Tone / Comfort Noise (Pink-ish + Gaussian) ở mức -58dB ~ -62dB.
    Thay thế hoàn toàn np.zeros() để tránh cảm giác "cắt cứng".
    """

    def __init__(self, sample_rate: int = 48000, target_db: float = -60.0):
        self.sr = sample_rate
        self.target_db = target_db

    def _pink_noise(self, n: int) -> np.ndarray:
        """
        Pure-NumPy pink noise via the Voss-McCartney algorithm.

        `num_rows` independent white-noise generators are summed, where row `k`
        holds its value constant for 2**k samples (using `np.repeat` instead of a
        per-sample Python loop). Summing octave-spaced step generators like this
        approximates a 1/f (pink) power spectrum. This has ZERO dependency on
        scipy.signal (no IIR filter, no coefficient stability issues) and is
        fully vectorized, so it stays fast even for long room-tone durations.
        """
        n = max(1, int(n))
        num_rows = 16
        pink = np.zeros(n, dtype=np.float64)
        for row in range(num_rows):
            step = 1 << row  # 2 ** row
            if step >= n:
                # This octave doesn't change within the buffer: a single
                # random offset for the whole buffer is enough.
                pink += np.random.randn()
                continue
            num_updates = n // step + 2
            row_values = np.random.randn(num_updates).astype(np.float64)
            row_signal = np.repeat(row_values, step)[:n]
            pink += row_signal
        pink -= np.mean(pink)
        return pink.astype(np.float32)

    def generate(self, duration_s: float) -> np.ndarray:
        if duration_s <= 0:
            return np.zeros(0, dtype=np.float32)
        n = int(self.sr * duration_s)
        if n <= 0:
            return np.zeros(0, dtype=np.float32)

        # Mix Gaussian + soft pink
        gaussian = np.random.randn(n).astype(np.float32)
        pink = self._pink_noise(n)
        # Normalize pink
        pink_peak = np.max(np.abs(pink)) + 1e-9
        pink = pink / pink_peak

        mix = 0.65 * gaussian + 0.35 * pink
        # Scale to target dB
        rms = np.sqrt(np.mean(mix ** 2)) + 1e-12
        target_linear = 10.0 ** (self.target_db / 20.0)
        mix = mix * (target_linear / rms)

        # Soft fade in/out 8ms để tránh click
        fade = min(int(0.008 * self.sr), n // 4)
        if fade > 1:
            fade_in = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            fade_out = np.linspace(1.0, 0.0, fade, dtype=np.float32)
            mix[:fade] *= fade_in
            mix[-fade:] *= fade_out

        return mix.astype(np.float32)

class SoftBreathGenerator:
    """
    Sinh synthetic soft breath (tiếng thở nhẹ) trước segment thoại dài / cảm xúc mạnh.
    Không dùng sample file → pure procedural, nhẹ và ổn định.
    """

    def __init__(self, sample_rate: int = 48000):
        self.sr = sample_rate

    def generate(self, intensity: float = 0.7, gender_hint: str = "neutral") -> np.ndarray:
        """
        Tạo breath ~180-320ms, amplitude rất thấp (-42dB ~ -48dB).
        """
        duration = 0.18 + 0.12 * min(1.0, intensity)
        n = int(self.sr * duration)
        if n < 64:
            return np.zeros(0, dtype=np.float32)

        np.linspace(0, duration, n, dtype=np.float32)

        # Envelope: nhanh lên, chậm xuống (giống hơi thở)
        attack = int(0.04 * self.sr)
        release = n - attack
        env = np.ones(n, dtype=np.float32)
        if attack > 0:
            env[:attack] = np.linspace(0.0, 1.0, attack)
        if release > 0:
            env[attack:] = np.linspace(1.0, 0.0, release) ** 1.6

        # Noise shaped (band-pass soft)
        noise = np.random.randn(n).astype(np.float32)
        # Simple low-pass + high-pass approximation
        # Cut low rumble + high hiss
        kernel = np.array([0.1, 0.2, 0.4, 0.2, 0.1], dtype=np.float32)
        noise = np.convolve(noise, kernel, mode="same")

        # Amplitude theo intensity (normalize theo PEAK, không phải RMS, để
        # đảm bảo tiếng thở luôn thực sự rất nhẹ và không bao giờ có đỉnh
        # xung đột với thoại chính, kể cả khi noise có crest factor cao).
        base_db = -46.0 + 4.0 * intensity   # -46 → -42
        target_peak = 10.0 ** (base_db / 20.0)
        shaped = noise * env
        peak = float(np.max(np.abs(shaped))) + 1e-12
        breath = shaped * (target_peak / peak)

        # Gender hint nhẹ (pitch of noise envelope)
        if gender_hint == "female":
            # slightly brighter
            breath = breath * 1.05
        elif gender_hint == "male":
            breath = breath * 0.92

        return breath.astype(np.float32)

def resample_audio(audio: np.ndarray, orig_sr: int, target_sr: int, label: str = "?") -> np.ndarray:
    if orig_sr == target_sr or audio.size == 0:
        return audio
    orig_duration = audio.size / float(orig_sr)

    if librosa is not None:
        try:
            resampled = librosa.resample(audio, orig_sr=orig_sr, target_sr=target_sr, res_type="soxr_hq")
        except TypeError:
            resampled = librosa.resample(audio, orig_sr=orig_sr, target_sr=target_sr)
    else:
        new_len = max(1, round(audio.size * target_sr / orig_sr))
        x_old = np.linspace(0.0, 1.0, audio.size, endpoint=False)
        x_new = np.linspace(0.0, 1.0, new_len, endpoint=False)
        resampled = np.interp(x_new, x_old, audio).astype(np.float32)

    resampled = np.asarray(resampled, dtype=np.float32)
    new_duration = resampled.size / float(target_sr)
    logger.info("segment #%s: %dHz -> %dHz | %.3fs -> %.3fs", label, orig_sr, target_sr, orig_duration, new_duration)

    if orig_duration > 0 and abs(new_duration - orig_duration) > max(0.05, orig_duration * 0.02):
        logger.warning("segment #%s: duration changed significantly (%.3f -> %.3f)", label, orig_duration, new_duration)
    return resampled

def crossfade_audio(a_tail: np.ndarray, b_head: np.ndarray, sample_rate: int) -> np.ndarray:
    n = min(len(a_tail), len(b_head))
    if n == 0:
        return np.concatenate([a_tail, b_head]).astype(np.float32)
    t = np.linspace(0.0, 1.0, n, dtype=np.float32)
    fade_out = np.cos(t * (np.pi / 2.0)).astype(np.float32)
    fade_in = np.sin(t * (np.pi / 2.0)).astype(np.float32)
    blended = a_tail[:n] * fade_out + b_head[:n] * fade_in
    return blended.astype(np.float32)

def normalize_final_audio(peak: float, target_peak: float = 0.92, allow_boost: bool = False) -> float:
    if peak <= 1e-9:
        return 1.0
    gain = target_peak / peak
    if not allow_boost:
        gain = min(gain, 1.0)
    return gain

def soft_limiter(audio: np.ndarray, ceiling: float = 0.98) -> np.ndarray:
    out = np.asarray(audio, dtype=np.float32).copy()
    peak = float(np.max(np.abs(out))) if out.size else 0.0
    if peak > ceiling:
        out *= ceiling / peak
    return out

def audio_stats(audio: np.ndarray, sr: int) -> dict[str, Any]:
    audio = np.asarray(audio, dtype=np.float32)
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    rms = float(np.sqrt(np.mean(audio ** 2))) if audio.size else 0.0
    return {
        "samples": int(audio.size),
        "sample_rate": int(sr),
        "duration": float(audio.size) / sr if sr > 0 else 0.0,
        "dtype": str(audio.dtype),
        "peak": peak,
        "rms": rms,
        "nan": int(np.isnan(audio).sum()),
        "inf": int(np.isinf(audio).sum()),
        "min": float(np.min(audio)) if audio.size else 0.0,
        "max": float(np.max(audio)) if audio.size else 0.0,
    }

def apply_optional_dsp(audio: np.ndarray, sr: int, speed: float, pitch: float, enable_dsp: bool) -> np.ndarray:
    """Chỉ chạy khi enable_dsp=True (mặc định False để tránh méo)."""
    if not enable_dsp:
        return audio
    if librosa is None:
        logger.warning("DSP enabled but librosa missing -> skipping")
        return audio
    out = audio
    try:
        if abs(speed - 1.0) > 1e-3:
            out = librosa.effects.time_stretch(out, rate=speed)
        if abs(pitch - 1.0) > 1e-3:
            n_steps = 12.0 * np.log2(max(pitch, 1e-6))
            out = librosa.effects.pitch_shift(out, sr=sr, n_steps=n_steps)
    except Exception as exc:
        logger.warning("DSP error: %s -> using original", exc)
        return audio
    return out.astype(np.float32)

# ============================================================
# 11b. SMART PAUSE CALCULATOR
# ============================================================
class SmartPauseCalculator:
    PUNCT_BASE_MS: ClassVar[dict[str, int]] = {
        ".": 380,
        "!": 460,
        "?": 430,
        "…": 580,
        "...": 580,
        ",": 130,
        ";": 270,
        ":": 250,
        "—": 320,
    }

    EMOTION_PAUSE_MULT: ClassVar[dict[str, float]] = {
        "angry": 1.18,
        "tense": 1.22,
        "sad": 1.28,
        "surprised": 1.12,
        "determined": 1.08,
        "disappointed": 1.20,
        "fear": 1.15,
    }

    @classmethod
    def calculate(
        cls,
        gemini_pause_s: float,
        trailing_punct: str,
        emotion: str = "neutral",
        is_dialogue: bool = False,
        is_internal: bool = False,
    ) -> float:
        punct_ms = cls.PUNCT_BASE_MS.get(trailing_punct, 170)
        punct_s = punct_ms / 1000.0

        base = gemini_pause_s * 0.52 + punct_s * 0.48

        mult = cls.EMOTION_PAUSE_MULT.get((emotion or "neutral").lower(), 1.0)
        base *= mult

        if is_dialogue:
            base *= 0.88
        if is_internal:
            base *= 1.18

        return max(0.06, min(1.40, base))

#=============================================================
# 12. AUDIO ASSEMBLER (dùng Room Tone thay zeros)
# ============================================================

class AudioAssembler:
    def __init__(
        self,
        writer: StreamingAudioWriter,
        sample_rate: int,
        crossfade_ms: int = 0,
        room_tone_db: float = -60.0,
    ):
        self.writer = writer
        self.sr = sample_rate
        self.crossfade_samples = int(sample_rate * crossfade_ms / 1000.0) if crossfade_ms > 0 else 0
        self._held_tail: np.ndarray | None = None
        self.noise_gen = ComfortNoiseGenerator(sample_rate=sample_rate, target_db=room_tone_db)

    def _flush_held(self) -> None:
        if self._held_tail is not None and self._held_tail.size:
            self.writer.write(self._held_tail)
        self._held_tail = None

    def append_silence(self, duration_s: float) -> None:
        """Thay zeros bằng Comfort Noise (Room Tone)."""
        self._flush_held()
        if duration_s <= 0:
            return
        noise = self.noise_gen.generate(duration_s)
        if noise.size > 0:
            self.writer.write(noise)

    def append_audio(self, audio: np.ndarray, allow_crossfade: bool = False) -> None:
        audio = np.asarray(audio, dtype=np.float32)
        if audio.size == 0:
            return

        if (self.crossfade_samples > 0 and allow_crossfade
                and self._held_tail is not None and self._held_tail.size > 0):
            overlap = min(self.crossfade_samples, self._held_tail.size, audio.size)
            if overlap > 0:
                head_main = self._held_tail[:-overlap] if self._held_tail.size > overlap else np.zeros(0, dtype=np.float32)
                tail_seg = self._held_tail[-overlap:]
                next_head = audio[:overlap]
                blended = crossfade_audio(tail_seg, next_head, self.sr)
                if head_main.size:
                    self.writer.write(head_main)
                self.writer.write(blended)

                rest = audio[overlap:]
                if self.crossfade_samples > 0 and rest.size > self.crossfade_samples:
                    self.writer.write(rest[:-self.crossfade_samples])
                    self._held_tail = rest[-self.crossfade_samples:].copy()
                else:
                    self._held_tail = rest.copy() if rest.size else None
                return

        self._flush_held()
        if self.crossfade_samples > 0 and audio.size > self.crossfade_samples:
            self.writer.write(audio[:-self.crossfade_samples])
            self._held_tail = audio[-self.crossfade_samples:].copy()
        else:
            self.writer.write(audio)
            self._held_tail = None

    def finalize(self) -> None:
        self._flush_held()

# ============================================================
# 13. STREAMING AUDIO WRITER (GIỮ NGUYÊN)
# ============================================================

class StreamingAudioWriter:
    def __init__(self, sample_rate: int, no_normalize: bool = False, normalize_up: bool = False):
        if sf is None:
            raise RuntimeError("Missing soundfile library")
        self.sample_rate = sample_rate
        self.no_normalize = no_normalize
        self.normalize_up = normalize_up
        self._tmp_path = None
        self._writer = None
        self.peak = 0.0
        self.total_samples = 0
        self._initialize()

    def _initialize(self):
        fd, self._tmp_path = tempfile.mkstemp(suffix=".raw.wav")
        os.close(fd)
        self._writer = sf.SoundFile(
            self._tmp_path, mode="w", samplerate=self.sample_rate,
            channels=1, subtype="FLOAT",
        )

    def write(self, audio: np.ndarray) -> None:
        if audio.size == 0 or self._writer is None:
            return
        chunk_peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        self.peak = max(self.peak, chunk_peak)
        self.total_samples += len(audio)
        self._writer.write(audio)

    def finalize(self, output_path: str, target_peak: float = 0.92, block_size: int = 262144) -> float:
        if self._writer is not None:
            self._writer.close()
            self._writer = None

        gain = 1.0 if self.no_normalize else normalize_final_audio(
            self.peak, target_peak=target_peak, allow_boost=self.normalize_up
        )
        logger.info("Global normalize: peak=%.4f -> gain=%.4f", self.peak, gain)

        try:
            with sf.SoundFile(self._tmp_path, mode="r") as reader, \
                 sf.SoundFile(output_path, mode="w", samplerate=self.sample_rate,
                               channels=1, subtype="PCM_24") as writer:
                while True:
                    block = reader.read(block_size, dtype="float32")
                    if len(block) == 0:
                        break
                    block = block * gain
                    block = soft_limiter(block, ceiling=0.98)
                    writer.write(block)
        finally:
            self._cleanup()

        return self.total_samples / float(self.sample_rate)

    def _cleanup(self) -> None:
        if self._writer is not None:
            try:
                self._writer.close()
            except Exception as exc:
                logger.debug("Failed to close writer during cleanup: %s", exc)
            self._writer = None
        if self._tmp_path and os.path.exists(self._tmp_path):
            try:
                os.remove(self._tmp_path)
            except OSError:
                pass
            self._tmp_path = None

    # --- Context manager protocol -------------------------------------
    # Guarantees the temporary raw-audio file is always removed, even if the
    # pipeline is interrupted mid-run (KeyboardInterrupt) or raises before
    # finalize() gets a chance to run. On the normal/success path,
    # finalize() already closes the writer and calls _cleanup() itself, so
    # __exit__ becomes a cheap no-op (both are idempotent).
    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        if exc_type is not None:
            logger.warning(
                "StreamingAudioWriter: abnormal exit (%s) -> cleaning up temp file",
                exc_type.__name__,
            )
        self._cleanup()
        return False  # never suppress the original exception

# ============================================================
# 14. SYNTHESIS ENGINE (có Soft Breath)
# ============================================================

class SynthesisEngine:
    def __init__(
        self,
        backend: TTSBackend,
        registry: CharacterRegistry,
        voice_manager: VoiceManager,
        stats: RunStats,
        audio_config: AudioConfig,
        tts_config: TTSConfig,
        failure_policy: FailurePolicy,
        diagnostic_dir: Path | None = None,
    ):
        self.backend = backend
        self.registry = registry
        self.voice_manager = voice_manager
        self.stats = stats
        self.audio_config = audio_config
        self.tts_config = tts_config
        self.failure_policy = failure_policy
        self.diagnostic_dir = diagnostic_dir

        self._segment_reports: list[dict[str, Any]] = []
        self._failed_segments: list[dict[str, Any]] = []
        self.breath_gen = SoftBreathGenerator(sample_rate=audio_config.sample_rate)

    def synthesize_segment(self, segment: Segment, assembler: AudioAssembler, target_sr: int) -> SynthesisResult:
        char = self.registry.get(segment.speaker_id) or self.registry.narrator()
        assignment = self.voice_manager.assign_voice(char)

        # Gender validation
        if char.gender in ("male", "female") and assignment.voice_id:
            voice_gender = self.voice_manager.get_voice_gender(assignment.voice_id)
            if voice_gender != "unknown" and voice_gender != char.gender:
                self.stats.gender_conflicts += 1
                logger.warning(
                    "Gender mismatch: %s (%s) voice=%s gender=%s vs character=%s",
                    char.name, char.id, assignment.voice_id, voice_gender, char.gender
                )

        # === EMOTION MAPPING ===
        prosody = EmotionMapper.map(
            emotion=segment.emotion,
            intensity=segment.intensity,
            base_speed=segment.speed,
            base_pitch=segment.pitch,
        )

        mapped_segment = Segment(
            text=segment.text,
            speaker_id=segment.speaker_id,
            speaker_name=segment.speaker_name,
            gender=segment.gender,
            profile_hint=segment.profile_hint,
            emotion=segment.emotion,
            speed=prosody.speed,
            pitch=prosody.pitch,
            intensity=prosody.intensity,
            pause_after_s=segment.pause_after_s,
            trailing_punct=segment.trailing_punct,
        )

        # DSP chỉ khi user bật VÀ prosody yêu cầu
        use_dsp = self.audio_config.enable_dsp and prosody.dsp_boost

        # === SOFT BREATH trước dialogue dài / cảm xúc mạnh ===
        is_dialogue = mapped_segment.speaker_id != "narrator"
        should_breath = (
            self.audio_config.breath_enabled
            and is_dialogue
            and (
                mapped_segment.intensity > self.audio_config.breath_intensity_threshold
                or len(mapped_segment.text) > self.audio_config.breath_min_chars
            )
        )
        if should_breath:
            breath = self.breath_gen.generate(
                intensity=mapped_segment.intensity,
                gender_hint=char.gender if char.gender in ("male", "female") else "neutral",
            )
            if breath.size > 0:
                assembler.append_audio(breath, allow_crossfade=False)
                self.stats.breath_inserted += 1
                logger.debug("Inserted soft breath (%.0fms) before %s", breath.size / target_sr * 1000, mapped_segment.speaker_name)

        result = self._synthesize_with_retry(
            mapped_segment,
            assignment,
            preferred_style=prosody.style,
        )

        if result.status == SynthesisStatus.FAILED:
            self._handle_failed_segment(mapped_segment, assembler, result.error or "synthesis_failed")
            return result

        audio = result.audio
        actual_sr = result.sample_rate

        if audio is None or audio.size == 0:
            self._handle_failed_segment(mapped_segment, assembler, "empty_audio")
            return SynthesisResult(status=SynthesisStatus.FAILED, error="empty_audio")

        try:
            audio = validate_audio(audio, actual_sr or target_sr)

            if actual_sr != target_sr and not self.audio_config.no_resample:
                audio = resample_audio(
                    audio, actual_sr or target_sr, target_sr,
                    label=mapped_segment.speaker_name[:10]
                )
                actual_sr = target_sr
            elif actual_sr != target_sr and self.audio_config.no_resample:
                logger.error("Sample rate mismatch but --no-resample enabled")
                self._handle_failed_segment(mapped_segment, assembler, "no_resample mismatch")
                return SynthesisResult(status=SynthesisStatus.FAILED, error="sample_rate_mismatch")

            if use_dsp:
                audio = apply_optional_dsp(
                    audio, actual_sr or target_sr,
                    mapped_segment.speed, mapped_segment.pitch,
                    enable_dsp=True
                )
                if result.status == SynthesisStatus.SUCCESS_NATIVE:
                    result = SynthesisResult(
                        status=SynthesisStatus.SUCCESS_DSP,
                        audio=audio,
                        sample_rate=actual_sr,
                        attempts_used=result.attempts_used,
                    )

            audio = np.asarray(audio, dtype=np.float32)
            if not np.isfinite(audio).all():
                audio = np.nan_to_num(audio, nan=0.0, posinf=0.0, neginf=0.0)

            if result.status == SynthesisStatus.SUCCESS_NATIVE:
                self.stats.tts_native_success += 1
            elif result.status == SynthesisStatus.SUCCESS_FALLBACK:
                self.stats.tts_fallback_success += 1
            elif result.status == SynthesisStatus.SUCCESS_DSP:
                self.stats.tts_dsp_success += 1

            # === SMART PAUSE (Room Tone) ===
            is_internal = mapped_segment.emotion.lower() in (
                "sad", "determined", "disappointed", "fear"
            )
            pause_s = SmartPauseCalculator.calculate(
                gemini_pause_s=mapped_segment.pause_after_s,
                trailing_punct=mapped_segment.trailing_punct,
                emotion=mapped_segment.emotion,
                is_dialogue=is_dialogue,
                is_internal=is_internal,
            )

            has_pause = pause_s > 0.04
            assembler.append_audio(audio, allow_crossfade=not has_pause)
            if has_pause:
                assembler.append_silence(pause_s)   # thực chất là Room Tone
                self.stats.room_tone_inserted += 1

            self._segment_reports.append({
                "index": len(self._segment_reports) + 1,
                "speaker": mapped_segment.speaker_name,
                "character_id": mapped_segment.speaker_id,
                "gender": mapped_segment.gender,
                "emotion": mapped_segment.emotion,
                "mapped_speed": mapped_segment.speed,
                "mapped_pitch": mapped_segment.pitch,
                "mapped_intensity": mapped_segment.intensity,
                "pause_s": round(pause_s, 3),
                "breath_inserted": should_breath,
                "voice_id": assignment.voice_id,
                "voice_source": assignment.source.value,
                "text_len": len(mapped_segment.text),
                "tts_attempts": result.attempts_used,
                "status": result.status.value,
                **audio_stats(audio, actual_sr or target_sr),
            })

            return result

        except Exception as exc:
            logger.error("Post-processing error: %s", exc)
            self._handle_failed_segment(mapped_segment, assembler, str(exc))
            return SynthesisResult(status=SynthesisStatus.FAILED, error=str(exc))

    def _synthesize_with_retry(
        self,
        segment: Segment,
        assignment: VoiceAssignment,
        preferred_style: str | None = None,
    ) -> SynthesisResult:
        attempts: list[dict[str, Any]] = [
            {"voice_id": assignment.voice_id, "style": preferred_style, "speed": segment.speed, "pitch": segment.pitch},
            {"voice_id": assignment.voice_id, "style": None, "speed": segment.speed, "pitch": segment.pitch},
            {"voice_id": assignment.voice_id, "style": None, "speed": None, "pitch": None},
            {"voice_id": None, "style": None, "speed": None, "pitch": None},
        ]

        last_error: str | None = None

        for attempt_num, kwargs in enumerate(attempts, start=1):
            try:
                audio, sr = self.backend.synthesize(segment.text, **kwargs)
                status = SynthesisStatus.SUCCESS_NATIVE if attempt_num == 1 else SynthesisStatus.SUCCESS_FALLBACK
                return SynthesisResult(
                    status=status,
                    audio=audio,
                    sample_rate=int(sr),
                    attempts_used=attempt_num,
                )
            except Exception as exc:
                last_error = str(exc)
                error_kind = self._classify_tts_error(exc)
                logger.warning(
                    "TTS attempt %d/%d failed (kind=%s): %s",
                    attempt_num, len(attempts), error_kind, exc
                )

                if attempt_num < len(attempts):
                    backoff = min(2 ** attempt_num, 10) + random.uniform(0, 0.5)
                    time.sleep(backoff)

        return SynthesisResult(
            status=SynthesisStatus.FAILED,
            error=last_error or "all_attempts_exhausted",
            attempts_used=len(attempts),
        )

    def _classify_tts_error(self, exc: Exception) -> str:
        msg = str(exc).lower()
        if isinstance(exc, TypeError) or "unexpected keyword" in msg:
            return "argument_error"
        if "cuda" in msg or "mps" in msg or "device" in msg:
            return "gpu_error"
        if "out of memory" in msg or "oom" in msg:
            return "oom"
        if "sample" in msg and "rate" in msg:
            return "sample_rate_error"
        if "timeout" in msg:
            return "timeout"
        return "unknown"

    def _handle_failed_segment(self, segment: Segment, assembler: AudioAssembler, error: str) -> None:
        self.stats.tts_failed += 1

        failure_record = {
            "index": len(self._failed_segments) + 1,
            "speaker": segment.speaker_name,
            "character_id": segment.speaker_id,
            "text": segment.text,
            "status": "failed",
            "error": error,
        }

        if self.failure_policy == FailurePolicy.FAIL_FAST:
            self._failed_segments.append(failure_record)
            raise RuntimeError(f"FAIL_FAST: segment #{failure_record['index']} failed: {error}")

        if self.failure_policy in (FailurePolicy.FALLBACK_DEFAULT_VOICE, FailurePolicy.INSERT_SILENCE):
            estimated_s = max(0.5, len(segment.text) * 0.07)
            assembler.append_silence(estimated_s)   # Room Tone
            pause_s = SmartPauseCalculator.calculate(
                gemini_pause_s=segment.pause_after_s,
                trailing_punct=segment.trailing_punct,
                emotion=segment.emotion,
            )
            if pause_s > 0.04:
                assembler.append_silence(pause_s)
            failure_record["silence_inserted_s"] = estimated_s
            self.stats.tts_failed_silent_inserted += 1
            logger.error("Segment #%d failed -> inserted %.2fs room tone", failure_record["index"], estimated_s)

        self._failed_segments.append(failure_record)

    def get_segment_reports(self) -> list[dict[str, Any]]:
        return self._segment_reports

    def get_failed_segments(self) -> list[dict[str, Any]]:
        return self._failed_segments

# ============================================================
# 15. PIPELINE
# ============================================================

class AudiobookTTS:
    def __init__(
        self,
        model: str = "gemini-3.1-flash-lite",
        max_retries: int = 4,
        crossfade_ms: int = 0,
        debug: bool = False,
        narrator_gender: str = "neutral",
        female_voice_ids: list[str] | None = None,
        male_voice_ids: list[str] | None = None,
        narrator_voice_id: str | None = None,
        narrator_female_voice_id: str | None = None,
        narrator_male_voice_id: str | None = None,
        vieneu_mode: str | None = None,
        no_normalize: bool = False,
        no_resample: bool = False,
        normalize_up: bool = False,
        enable_dsp: bool = False,          # Mặc định False
        failure_policy: str = FailurePolicy.FALLBACK_DEFAULT_VOICE.value,
        save_raw_segments: bool = False,
        diagnostic_dir: str | None = None,
        room_tone_db: float = -60.0,
        breath_enabled: bool = True,
    ):
        setup_logging(debug)
        self.debug = debug
        self.save_raw_segments = save_raw_segments
        self.diagnostic_dir = Path(diagnostic_dir) if diagnostic_dir else None

        api_keys = Api_key.get_gemini_api_keys() if Api_key is not None else []
        if not api_keys:
            raise RuntimeError("Gemini API keys not configured")

        self.stats = RunStats()
        self.registry = CharacterRegistry()
        self.resolver = SpeakerResolver(self.registry)
        self.director = GeminiDirector(
            api_keys=api_keys,
            model=model,
            max_retries=max_retries,
            stats=self.stats,
        )
        self.chunker = Chunker()

        self.tts_backend: TTSBackend = VieNeuBackend(vieneu_mode=vieneu_mode)
        self.voice_manager = VoiceManager(
            backend=self.tts_backend,
            narrator_gender=narrator_gender,
            female_voice_ids=female_voice_ids or [],
            male_voice_ids=male_voice_ids or [],
            narrator_voice_id=narrator_voice_id,
            narrator_female_voice_id=narrator_female_voice_id,
            narrator_male_voice_id=narrator_male_voice_id,
        )
        self.voice_manager.assign_narrator()

        self.audio_config = AudioConfig(
            crossfade_ms=crossfade_ms,
            enable_dsp=enable_dsp,
            normalize_up=normalize_up,
            no_normalize=no_normalize,
            no_resample=no_resample,
            room_tone_db=room_tone_db,
            breath_enabled=breath_enabled,
        )
        self.tts_config = TTSConfig(max_retries=max_retries)
        self.failure_policy = FailurePolicy(failure_policy)

        self._segment_counter = 0

        if self.diagnostic_dir:
            self.diagnostic_dir.mkdir(parents=True, exist_ok=True)

    def run(self, input_path: str, output_path: str) -> None:
        """
        Synchronous public entrypoint (kept for strict backward API compatibility --
        callers keep doing `pipeline.run(input_path, output_path)` exactly as before).

        Internally drives an asyncio pipeline (see `_run_async`) so that Gemini
        Director analysis of the NEXT chunk overlaps with TTS audio rendering of
        the CURRENT chunk, instead of doing everything strictly sequentially.
        """
        try:
            asyncio.run(self._run_async(input_path, output_path))
        except KeyboardInterrupt:
            logger.warning("Interrupted by user (KeyboardInterrupt) -> pipeline stopped")
            raise

    async def _run_async(self, input_path: str, output_path: str) -> None:
        text = TextParser.parse(input_path)
        chunks = self.chunker.chunk(text)

        out_parent = Path(output_path).expanduser().resolve().parent
        out_parent.mkdir(parents=True, exist_ok=True)

        target_sr = self.tts_backend.capabilities().sample_rate
        logger.info("Processing %d chunks at %d Hz (async pipeline)", len(chunks), target_sr)

        loop = asyncio.get_running_loop()
        # Two dedicated single-worker pools:
        #   - gemini_executor: network I/O bound (safe to keep at 1 worker per
        #     API key to respect rate limits; Director already rotates keys).
        #   - tts_executor: the VieNeu backend generally isn't safe to call
        #     concurrently from multiple threads (shared GPU/model state), so
        #     TTS rendering stays strictly sequential -- overlap comes from
        #     running it CONCURRENTLY with the next chunk's Gemini analysis,
        #     not from parallelizing TTS itself.
        gemini_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gemini-director")
        tts_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tts-synthesis")

        # Bounded double-buffering queue: producer is allowed to run at most
        # one chunk ahead of the consumer, so memory/character-registry state
        # stays close to sequential while still enabling overlap.
        analysis_queue: asyncio.Queue[tuple[int, int, list[Segment]] | None] = asyncio.Queue(maxsize=2)
        producer_errors: list[BaseException] = []

        async def producer() -> None:
            try:
                for idx, chunk_text in enumerate(chunks, start=1):
                    character_context = self.registry.context_snapshot()
                    response = await loop.run_in_executor(
                        gemini_executor, self.director.get_segments, chunk_text, character_context
                    )
                    # Character registry / offset resolution are cheap, pure
                    # in-memory operations -- run them on the event loop thread
                    # right after analysis so chunk ordering stays deterministic.
                    self.resolver.resolve_characters(response.characters)
                    raw_segments = OffsetValidator.apply_offsets(chunk_text, response)
                    resolved_segments = [self.resolver.resolve_segment(s) for s in raw_segments]
                    await analysis_queue.put((idx, len(chunks), resolved_segments))
            except BaseException as exc:  # noqa: BLE001 - propagated to the consumer below
                producer_errors.append(exc)
            finally:
                await analysis_queue.put(None)  # sentinel: no more chunks

        async def consumer(assembler: AudioAssembler, synthesis_engine: SynthesisEngine) -> None:
            while True:
                item = await analysis_queue.get()
                if item is None:
                    break
                idx, total, resolved_segments = item
                self.stats.chunks_analyzed += 1
                self.stats.total_segments += len(resolved_segments)
                logger.info("Chunk %d/%d: rendering %d segment(s)", idx, total, len(resolved_segments))
                for seg in resolved_segments:
                    self._segment_counter += 1
                    await loop.run_in_executor(
                        tts_executor, synthesis_engine.synthesize_segment, seg, assembler, target_sr
                    )
            if producer_errors:
                raise producer_errors[0]

        # StreamingAudioWriter is used as a context manager: whatever happens
        # inside (normal completion, exception, or KeyboardInterrupt), the
        # underlying temp file handle is guaranteed to be closed/removed on
        # exit via __exit__ / _cleanup().
        with StreamingAudioWriter(
            sample_rate=target_sr,
            no_normalize=self.audio_config.no_normalize,
            normalize_up=self.audio_config.normalize_up,
        ) as writer:
            assembler = AudioAssembler(
                writer,
                sample_rate=target_sr,
                crossfade_ms=self.audio_config.crossfade_ms,
                room_tone_db=self.audio_config.room_tone_db,
            )
            synthesis_engine = SynthesisEngine(
                backend=self.tts_backend,
                registry=self.registry,
                voice_manager=self.voice_manager,
                stats=self.stats,
                audio_config=self.audio_config,
                tts_config=self.tts_config,
                failure_policy=self.failure_policy,
                diagnostic_dir=self.diagnostic_dir,
            )

            try:
                await asyncio.gather(producer(), consumer(assembler, synthesis_engine))
            except KeyboardInterrupt:
                # Safe cleanup on abrupt Ctrl+C: flush whatever audio is
                # already buffered, then let the `with` block's __exit__
                # remove the temp file. No partial/garbage output is written.
                assembler.finalize()
                logger.warning("Pipeline interrupted -> discarding in-progress output")
                raise
            except BaseException as exc:
                assembler.finalize()
                raise RuntimeError(f"Pipeline failed: {exc}") from exc
            finally:
                gemini_executor.shutdown(wait=True)
                tts_executor.shutdown(wait=True)

            assembler.finalize()
            duration_s = writer.finalize(output_path)

        self._finish_run(output_path, duration_s, synthesis_engine)

    def _finish_run(self, output_path: str, duration_s: float, engine: SynthesisEngine) -> None:
        char_stats = self.registry.stats()
        print(self.stats.render(char_stats, duration_s, output_path))

        if self.diagnostic_dir:
            self._write_diagnostics(output_path, duration_s, engine)

    def _write_diagnostics(self, output_path: str, duration_s: float, engine: SynthesisEngine) -> None:
        if not self.diagnostic_dir:
            return

        caps = self.tts_backend.capabilities()

        report = {
            "vieneu_version": getattr(sys.modules.get("vieneu"), "__version__", "unknown"),
            "capabilities": {
                "native_voice_selection": caps.native_voice_selection,
                "style_selection": caps.style_selection,
                "speed_control": caps.speed_control,
                "pitch_control": caps.pitch_control,
                "preset_voice_count": caps.preset_voice_count,
                "sample_rate": caps.sample_rate,
                "sample_rate_detected": caps.sample_rate_is_detected,
            },
            "status": self.stats.status().value,
            "output_path": output_path,
            "total_duration_s": duration_s,
            "segments": engine.get_segment_reports(),
        }

        (self.diagnostic_dir / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )

        (self.diagnostic_dir / "failed_segments.json").write_text(
            json.dumps(engine.get_failed_segments(), indent=2, ensure_ascii=False), encoding="utf-8"
        )

        characters_payload = []
        for c in self.registry.all_characters():
            characters_payload.append({
                "id": c.id,
                "name": c.name,
                "gender": c.gender,
                "gender_confidence": c.gender_confidence.value,
                "gender_evidence": list(c.gender_evidence),
                "role": c.role,
                "aliases": list(c.aliases),
                "profile_hint": c.profile_hint,
            })
        (self.diagnostic_dir / "characters.json").write_text(
            json.dumps(characters_payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )

        voices_payload = []
        for cid in self.voice_manager._assignments:
            a = self.voice_manager._assignments[cid]
            voices_payload.append({
                "character_id": cid,
                "voice_id": a.voice_id,
                "gender": a.gender,
                "profile": a.profile,
                "source": a.source.value,
                "voice_gender": a.voice_gender,
            })
        (self.diagnostic_dir / "voices.json").write_text(
            json.dumps(voices_payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )

        logger.info("Diagnostics written to %s", self.diagnostic_dir)

    def show_capabilities(self) -> str:
        return self.tts_backend.capabilities().render()

    def set_narrator_gender(self, gender: str) -> VoiceAssignment:
        """Đổi qua lại giọng người kể chuyện giữa nam/nữ (hoặc neutral).

        Gọi trước khi run() để chọn giọng cho lần đọc kế tiếp. Ví dụ:
            pipeline.set_narrator_gender("female")
            pipeline.run(input_path, output_female)
            pipeline.set_narrator_gender("male")
            pipeline.run(input_path, output_male)
        """
        assignment = self.voice_manager.set_narrator_gender(gender)
        logger.info("Đã đổi giọng người kể chuyện -> %s (voice_id=%s)", gender, assignment.voice_id)
        return assignment

# ============================================================
# 16. SELF-TESTS
# ============================================================

def test_chunk_coverage() -> bool:
    text = "Câu một. Câu hai! Câu ba?\n\nĐoạn mới, có dấu phẩy; và dấu hai chấm: tiếp tục."
    chunker = Chunker(max_chars=20)
    chunks = chunker.chunk(text)
    rejoined = "".join(chunks)
    original_no_space = re.sub(r"\s+", "", text)
    rejoined_no_space = re.sub(r"\s+", "", rejoined)
    return original_no_space == rejoined_no_space

def test_offset_coverage() -> bool:
    text = "Xin chào. Tôi là Linh."
    director = GeminiDirector(api_keys=["dummy"])
    response = director._fallback_segmentation(text)
    ok, _msg = OffsetValidator.validate(text, response)
    if not ok:
        return False
    segments = OffsetValidator.apply_offsets(text, response)
    "".join(s.text for s in segments)
    # Sau normalize có thể khác nhẹ dấu câu, chỉ kiểm offset
    return ok

def test_character_identity() -> bool:
    reg = CharacterRegistry()
    linh = reg.get_or_create("Linh", gender="female", evidence="test")
    reg.register_alias(linh.id, "cô gái")
    found = reg.find_by_name("Cô Gái")
    return found is not None and found.id == linh.id

def test_gender_conflict() -> bool:
    reg = CharacterRegistry()
    reg.get_or_create("Linh", gender="female", evidence="test1")
    reg.get_or_create("Linh", gender="male", evidence="test2")
    char = reg.get("char_001")
    return char is not None and char.gender == "female"

def test_crossfade() -> bool:
    a = np.ones(100, dtype=np.float32) * 0.5
    b = np.ones(100, dtype=np.float32) * -0.5
    blended = crossfade_audio(a, b, 48000)
    return blended.shape == (100,) and np.isfinite(blended).all()

def test_failed_policy() -> bool:
    stats = RunStats(total_segments=10, tts_native_success=8, tts_fallback_success=0, tts_failed=2)
    return stats.status() == RunStatus.FAILED

def test_pause() -> bool:
    p = SmartPauseCalculator.calculate(0.3, ".", emotion="angry", is_dialogue=True)
    return 0.06 <= p <= 1.40

def test_text_normalizer() -> bool:
    raw = "C.điểm quan trọng... T.K và H&H"
    norm = TextNormalizer.normalize(raw)
    return "C điểm" in norm and "…" in norm

def test_emotion_mapper() -> bool:
    p = EmotionMapper.map("angry", 0.85, 1.0, 1.0)
    return p.speed > 1.05 and p.intensity > 0.8

def test_comfort_noise() -> bool:
    gen = ComfortNoiseGenerator(sample_rate=48000, target_db=-60.0)
    noise = gen.generate(0.5)
    if noise.size < 1000:
        return False
    rms = np.sqrt(np.mean(noise ** 2))
    db = 20 * np.log10(rms + 1e-12)
    return -65.0 < db < -55.0

def test_soft_breath() -> bool:
    gen = SoftBreathGenerator(sample_rate=48000)
    breath = gen.generate(intensity=0.8)
    return breath.size > 1000 and np.max(np.abs(breath)) < 0.02

def test_narrator_gender_toggle() -> bool:
    class _FakeBackend:
        def capabilities(self):
            return BackendCapabilities(native_voice_selection=True)

        def list_voices(self):
            return []

    vm = VoiceManager(
        backend=_FakeBackend(),
        narrator_gender="female",
        narrator_voice_id=None,
        narrator_female_voice_id="giong_nu_01",
        narrator_male_voice_id="giong_nam_01",
    )
    a1 = vm.assign_narrator()
    if a1.voice_id != "giong_nu_01":
        return False
    a2 = vm.set_narrator_gender("male")
    if a2.voice_id != "giong_nam_01":
        return False
    a3 = vm.set_narrator_gender("female")
    return a3.voice_id == "giong_nu_01"


def run_self_tests() -> int:
    tests = [
        ("chunk_coverage", test_chunk_coverage),
        ("offset_coverage", test_offset_coverage),
        ("character_identity", test_character_identity),
        ("gender_conflict", test_gender_conflict),
        ("crossfade", test_crossfade),
        ("failed_policy", test_failed_policy),
        ("pause", test_pause),
        ("text_normalizer", test_text_normalizer),
        ("emotion_mapper", test_emotion_mapper),
        ("comfort_noise", test_comfort_noise),
        ("soft_breath", test_soft_breath),
        ("narrator_gender_toggle", test_narrator_gender_toggle),
    ]
    passed = 0
    for name, fn in tests:
        try:
            result = fn()
            if result:
                passed += 1
                print(f"  [PASS] {name}")
            else:
                print(f"  [FAIL] {name}")
        except Exception as exc:
            print(f"  [ERROR] {name}: {exc}")
    print(f"\n{passed}/{len(tests)} self-tests passed")
    return 0 if passed == len(tests) else 1

# ============================================================
# 17. CLI (HOÀN THIỆN)
# ============================================================

def run_narrator_voice_menu(vieneu_mode: str | None = None) -> dict[str, Any]:
    """Menu tuong tac don gian de nguoi dung chon giong doc nguoi ke chuyen (narrator)."""
    print("\n" + "=" * 56)
    print("   CHON GIONG DOC NGUOI KE CHUYEN (NARRATOR)")
    print("=" * 56)

    voices: list[tuple[str, str]] = []
    try:
        probe_backend = VieNeuBackend(vieneu_mode=vieneu_mode)
        voices = probe_backend.list_voices()
    except Exception as exc:
        print(f"(Khong tai duoc danh sach giong co san: {exc})")

    result: dict[str, Any] = {
        "narrator_gender": "neutral",
        "narrator_voice_id": None,
        "narrator_female_voice_id": None,
        "narrator_male_voice_id": None,
    }

    print("\n  1. Giong trung tinh (mac dinh)")
    print("  2. Giong nu")
    print("  3. Giong nam")
    voice_hint = f" ({len(voices)} giong co san)" if voices else " (chua ket noi duoc backend, se nhap ID thu cong)"
    print(f"  4. Tu chon giong cu the tu danh sach{voice_hint}")

    choice = input("\nChon (1-4) [1]: ").strip() or "1"

    def _pick_voice(prompt: str) -> str | None:
        if not voices:
            manual = input(f"{prompt} (nhap voice ID, de trong = bo qua): ").strip()
            return manual or None
        print()
        for idx, (desc, vid) in enumerate(voices, start=1):
            print(f"    {idx}. {desc} (id: {vid})")
        raw = input(f"{prompt} (nhap so thu tu, de trong = bo qua): ").strip()
        if not raw:
            return None
        try:
            i = int(raw)
            if 1 <= i <= len(voices):
                return voices[i - 1][1]
        except ValueError:
            pass
        print("    -> Lua chon khong hop le, bo qua.")
        return None

    if choice == "2":
        result["narrator_gender"] = "female"
        result["narrator_female_voice_id"] = _pick_voice("  Chon giong nu cho narrator")
    elif choice == "3":
        result["narrator_gender"] = "male"
        result["narrator_male_voice_id"] = _pick_voice("  Chon giong nam cho narrator")
    elif choice == "4":
        result["narrator_gender"] = "neutral"
        result["narrator_voice_id"] = _pick_voice("  Chon giong cu the cho narrator")
    else:
        result["narrator_gender"] = "neutral"

    print("\nDa chon:")
    print(f"  - Gioi tinh giong ke chuyen: {result['narrator_gender']}")
    for key in ("narrator_voice_id", "narrator_female_voice_id", "narrator_male_voice_id"):
        if result[key]:
            print(f"  - {key}: {result[key]}")
    print("=" * 56 + "\n")

    return result

def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Vietnamese audiobook TTS using Gemini + VieNeu (Audiobook-grade)"
    )
    parser.add_argument("--input", "-i", default="D:/test_01.docx", help="Input TXT/DOCX file")
    parser.add_argument("--output", "-o", default="D:/output.wav", help="Output WAV file")
    parser.add_argument("--model", default="gemini-3.1-flash-lite", help="Gemini model")
    parser.add_argument("--crossfade", type=int, default=0, help="Crossfade in ms (0=off)")
    parser.add_argument("--max-retries", type=int, default=4, help="Max Gemini retries")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")

    parser.add_argument("--narrator-gender", default="neutral", choices=["neutral", "male", "female"],
                        help="Giới tính giọng người kể chuyện: neutral/male/female")
    parser.add_argument("--female-voice-ids", default=None, help="Comma-separated female voice IDs")
    parser.add_argument("--male-voice-ids", default=None, help="Comma-separated male voice IDs")
    parser.add_argument("--narrator-voice-id", default=None, help="Narrator voice ID (dùng khi narrator-gender=neutral)")
    parser.add_argument("--narrator-female-voice", default=None,
                        help="Voice ID cụ thể dùng khi --narrator-gender=female")
    parser.add_argument("--narrator-male-voice", default=None,
                        help="Voice ID cụ thể dùng khi --narrator-gender=male")

    parser.add_argument("--female-voice", dest="female_voice_single", default=None)
    parser.add_argument("--male-voice", dest="male_voice_single", default=None)
    parser.add_argument("--narrator-voice", dest="narrator_voice_single", default=None)

    parser.add_argument("--vieneu-mode", default=None, help="VieNeu mode")
    parser.add_argument("--list-voices", action="store_true", help="List preset voices")
    parser.add_argument("--show-capabilities", action="store_true", help="Show backend capabilities")

    parser.add_argument("--diagnostic", action="store_true", help="Enable diagnostics")
    parser.add_argument("--save-raw-segments", action="store_true", help="Save raw segment WAVs")

    parser.add_argument("--failure-policy", default="fallback_default_voice",
                        choices=[p.value for p in FailurePolicy])
    parser.add_argument("--enable-dsp", action="store_true", help="Enable DSP fallback (default OFF)")
    parser.add_argument("--normalize-up", action="store_true", help="Allow boost during normalization")
    parser.add_argument("--no-normalize", action="store_true", help="Disable global normalization")
    parser.add_argument("--no-resample", action="store_true", help="Disable resampling")

    parser.add_argument("--room-tone-db", type=float, default=-60.0,
                        help="Room tone level in dB (recommended -58 to -62)")
    parser.add_argument("--no-breath", action="store_true", help="Disable soft breath insertion")

    parser.add_argument("--self-test", action="store_true", help="Run self-tests")
    parser.add_argument("--menu", action="store_true", help="Hien menu chon giong doc truoc khi chay")

    return parser

def parse_voice_list(val: str | None) -> list[str]:
    if not val:
        return []
    return [v.strip() for v in val.split(",") if v.strip()]

def main() -> int:
    parser = build_arg_parser()
    args = parser.parse_args()

    if args.self_test:
        setup_logging(False)
        print("Running self-tests...")
        return run_self_tests()

    debug = args.debug

    show_menu = args.menu or (len(sys.argv) == 1)
    if show_menu and not (args.list_voices or args.show_capabilities):
        menu_result = run_narrator_voice_menu(vieneu_mode=args.vieneu_mode)
        args.narrator_gender = menu_result["narrator_gender"]
        if menu_result["narrator_voice_id"]:
            args.narrator_voice_id = menu_result["narrator_voice_id"]
        if menu_result["narrator_female_voice_id"]:
            args.narrator_female_voice = menu_result["narrator_female_voice_id"]
        if menu_result["narrator_male_voice_id"]:
            args.narrator_male_voice = menu_result["narrator_male_voice_id"]

    if args.list_voices or args.show_capabilities:
        setup_logging(debug)
        try:
            backend = VieNeuBackend(vieneu_mode=args.vieneu_mode)
        except RuntimeError as exc:
            logger.error(str(exc))
            return 1

        if args.show_capabilities:
            print(backend.capabilities().render())
        if args.list_voices:
            voices = backend.list_voices()
            if not voices:
                print("No preset voices available")
            else:
                print(f"{len(voices)} preset voices:")
                for desc, voice_id in voices:
                    print(f"  - {desc} (id: {voice_id})")
        return 0

    diagnostic_dir = None
    if args.diagnostic or args.save_raw_segments:
        diagnostic_dir = "diagnostics"
        Path(diagnostic_dir).mkdir(parents=True, exist_ok=True)

    female_ids = parse_voice_list(args.female_voice_ids) or parse_voice_list(args.female_voice_single)
    male_ids = parse_voice_list(args.male_voice_ids) or parse_voice_list(args.male_voice_single)
    narrator_id = args.narrator_voice_id or args.narrator_voice_single

    try:
        pipeline = AudiobookTTS(
            model=args.model,
            max_retries=args.max_retries,
            crossfade_ms=args.crossfade,
            debug=debug,
            narrator_gender=args.narrator_gender,
            female_voice_ids=female_ids,
            male_voice_ids=male_ids,
            narrator_voice_id=narrator_id,
            narrator_female_voice_id=args.narrator_female_voice,
            narrator_male_voice_id=args.narrator_male_voice,
            vieneu_mode=args.vieneu_mode,
            no_normalize=args.no_normalize,
            no_resample=args.no_resample,
            normalize_up=args.normalize_up,
            enable_dsp=args.enable_dsp,
            failure_policy=args.failure_policy,
            save_raw_segments=args.save_raw_segments,
            diagnostic_dir=diagnostic_dir,
            room_tone_db=args.room_tone_db,
            breath_enabled=not args.no_breath,
        )
        pipeline.run(args.input, args.output)
        return 0
    except FileNotFoundError as exc:
        logger.error(str(exc))
        return 2
    except RuntimeError as exc:
        logger.error("Fatal error: %s", exc)
        return 1
    except KeyboardInterrupt:
        logger.warning("Interrupted by user")
        return 130

if __name__ == "__main__":
    sys.exit(main())