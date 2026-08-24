"""Calculator engine unit tests."""

from __future__ import annotations

import pytest

from modules.calculator_engine import (
    CalculatorError,
    evaluate_expression,
    normalize_expression,
)


def test_basic_arithmetic():
    assert evaluate_expression("1+2") == "3"
    assert evaluate_expression("10-3") == "7"
    assert evaluate_expression("4x5") == "20"
    assert evaluate_expression("8:2") == "4"


def test_parentheses_and_float():
    assert evaluate_expression("(2+3)x4") == "20"
    assert evaluate_expression("1,5+1,5") == "3"


def test_division_by_zero():
    with pytest.raises(CalculatorError, match="chia cho 0"):
        evaluate_expression("1:0")


def test_invalid_expression():
    with pytest.raises(CalculatorError):
        evaluate_expression("2++")
    with pytest.raises(CalculatorError):
        evaluate_expression("abc")
    with pytest.raises(CalculatorError):
        evaluate_expression("")


def test_normalize():
    assert normalize_expression("2x3:1") == "2*3/1"


def test_malicious_expression_rejected():
    # No name lookups, imports, calls, or attribute access are possible
    # since the evaluator only walks a whitelist of AST node types.
    with pytest.raises(CalculatorError):
        evaluate_expression("__import__('os').system('echo hi')")
    with pytest.raises(CalculatorError):
        evaluate_expression("().__class__")
    with pytest.raises(CalculatorError):
        evaluate_expression("open('/etc/passwd')")


def test_nested_expression():
    assert evaluate_expression("((1+2)x(3+4))-5") == "16"
    assert evaluate_expression("-(2+3)") == "-5"


def test_whitespace_tolerant():
    assert evaluate_expression("  1 + 2  x 3 ") == "7"


def test_operator_precedence():
    assert evaluate_expression("2+3x4") == "14"
    assert evaluate_expression("2x3+4") == "10"


def test_expression_length_limit():
    with pytest.raises(CalculatorError, match="quá dài"):
        evaluate_expression("1+" * 150 + "1")
