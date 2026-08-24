import tkinter as tk
import warnings
from tkinter import messagebox, ttk

try:
    from mendeleev import element
    from mendeleev.fetch import fetch_table
except ImportError as _exc:  # pragma: no cover - defensive
    element = None
    fetch_table = None
    _MENDELEEV_IMPORT_ERROR = _exc
else:
    _MENDELEEV_IMPORT_ERROR = None

warnings.filterwarnings("ignore", category=FutureWarning)


# ============================================================
# CẤU HÌNH
# ============================================================

WINDOW_TITLE = "Periodic Table Explorer"
WINDOW_SIZE = "1450x850"

BG_MAIN = "#F4F7FB"
BG_PANEL = "#FFFFFF"
TEXT_PRIMARY = "#1F2937"
TEXT_SECONDARY = "#6B7280"
ACCENT = "#2563EB"
ACCENT_HOVER = "#1D4ED8"
BORDER = "#D9E1EC"

BLOCK_COLORS = {
    "s": {
        "bg": "#FDE2E4",
        "active": "#F8B4BB",
        "name": "s-block",
    },
    "p": {
        "bg": "#DCEAFE",
        "active": "#A9C7F7",
        "name": "p-block",
    },
    "d": {
        "bg": "#FFF2BF",
        "active": "#F5D76E",
        "name": "d-block",
    },
    "f": {
        "bg": "#DDF5E1",
        "active": "#A7DEB0",
        "name": "f-block",
    },
}

DEFAULT_BLOCK = {
    "bg": "#E5E7EB",
    "active": "#CBD5E1",
    "name": "Unknown",
}


# ============================================================
# ỨNG DỤNG
# ============================================================

class PeriodicTableApp:

    def __init__(self, root):
        self.root = root
        self.root.configure(bg=BG_MAIN)

        self.buttons = {}
        self.elements = {}
        self.selected_symbol = None

        self.setup_style()
        self.create_variables()
        self.build_ui()
        self.status_var.set("Đang chuẩn bị dữ liệu...")
        self.root.update_idletasks()

        try:
            self.load_data()
        except (ImportError, OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            # load_data phụ thuộc mendeleev + pandas; lỗi schema/IO → UI message rồi re-raise
            self.status_var.set(f"Lỗi tải dữ liệu: {exc}")
            messagebox.showerror(
                "Không thể tải dữ liệu",
                "Không thể tải dữ liệu mendeleev.\n\n"
                f"{exc}\n\n"
                "Hãy kiểm tra phiên bản mendeleev và pandas."
            )
            raise

        self.build_periodic_table()
        self.show_welcome()

    # ========================================================
    # STYLE
    # ========================================================

    def setup_style(self):
        style = ttk.Style()

        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(
            "Main.TFrame",
            background=BG_MAIN
        )

        style.configure(
            "Card.TFrame",
            background=BG_PANEL
        )

        style.configure(
            "Title.TLabel",
            background=BG_MAIN,
            foreground=TEXT_PRIMARY,
            font=("Segoe UI", 24, "bold")
        )

        style.configure(
            "Subtitle.TLabel",
            background=BG_MAIN,
            foreground=TEXT_SECONDARY,
            font=("Segoe UI", 10)
        )

        style.configure(
            "Section.TLabel",
            background=BG_PANEL,
            foreground=TEXT_PRIMARY,
            font=("Segoe UI", 12, "bold")
        )

        style.configure(
            "InfoKey.TLabel",
            background=BG_PANEL,
            foreground=TEXT_SECONDARY,
            font=("Segoe UI", 9)
        )

        style.configure(
            "InfoValue.TLabel",
            background=BG_PANEL,
            foreground=TEXT_PRIMARY,
            font=("Segoe UI", 10, "bold")
        )

        style.configure(
            "Search.TEntry",
            padding=8,
            font=("Segoe UI", 11)
        )

        style.configure(
            "Status.TLabel",
            background="#E9EEF5",
            foreground=TEXT_SECONDARY,
            font=("Segoe UI", 9)
        )

    # ========================================================
    # DATA
    # ========================================================

    def load_data(self):
        """Load element data with one bulk DB read instead of visualization helpers.

        This avoids the expensive startup path caused by create_vis_dataframe()
        followed by 118 individual element() queries.
        """
        self.status_var_safe("Đang tải dữ liệu nguyên tố...")

        # mendeleev recommends fetch_table() for bulk access.
        self.df = fetch_table("elements").copy()

        # Keep only rows that can be displayed.
        if "symbol" not in self.df.columns:
            raise RuntimeError("Không tìm thấy cột symbol trong dữ liệu mendeleev.")

        self.df = self.df[self.df["symbol"].notna()].copy()

        # Add periodic-table coordinates locally.
        self.df["x"] = self.df["group_id"]
        self.df["y"] = self.df["period"]

        # Lanthanides / actinides are displayed in the conventional two-row
        # detached f-block.
        self._fblock_positions = {}
        for i, atomic_number in enumerate(range(57, 72), start=4):
            self._fblock_positions[atomic_number] = (i, 9)
        for i, atomic_number in enumerate(range(89, 104), start=4):
            self._fblock_positions[atomic_number] = (i, 10)

        for idx, row in self.df.iterrows():
            try:
                z = int(row["atomic_number"])
            except (TypeError, ValueError):
                continue

            if z in self._fblock_positions:
                x, y = self._fblock_positions[z]
                self.df.at[idx, "x"] = x
                self.df.at[idx, "y"] = y

        # Batch element lookup. Newer mendeleev versions support lists/tuples.
        ids = []
        for _, row in self.df.iterrows():
            try:
                ids.append(int(row["atomic_number"]))
            except (TypeError, ValueError):
                pass

        try:
            batch = element(ids)
            if not isinstance(batch, (list, tuple)):
                batch = [batch]
        except (TypeError, ValueError, AttributeError, KeyError):
            # Safe fallback for older mendeleev versions (không nhận list Z).
            batch = []
            for z in ids:
                try:
                    batch.append(element(z))
                except (ValueError, TypeError, KeyError, AttributeError):
                    # mendeleev có thể raise với Z ngoài range / dữ liệu thiếu
                    continue

        for elem in batch:
            try:
                self.elements[str(elem.symbol).upper()] = elem
            except (AttributeError, TypeError, ValueError):
                continue

    def status_var_safe(self, text: str) -> None:
        """Set status only when the Tk StringVar already exists."""
        try:
            self.status_var.set(text)
        except (AttributeError, tk.TclError):
            pass

    # ========================================================
    # VARIABLES
    # ========================================================

    def create_variables(self):
        self.search_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Sẵn sàng")

        self.detail_vars = {
            "symbol": tk.StringVar(value="-"),
            "name": tk.StringVar(value="-"),
            "atomic_number": tk.StringVar(value="-"),
            "atomic_weight": tk.StringVar(value="-"),
            "period": tk.StringVar(value="-"),
            "group_id": tk.StringVar(value="-"),
            "block": tk.StringVar(value="-"),
            "atomic_radius": tk.StringVar(value="-"),
            "density": tk.StringVar(value="-"),
            "melting_point": tk.StringVar(value="-"),
            "boiling_point": tk.StringVar(value="-"),
            "electronic_configuration": tk.StringVar(value="-"),
        }

        self.header_symbol = tk.StringVar(value="—")
        self.header_name = tk.StringVar(value="Chưa chọn nguyên tố")
        self.header_number = tk.StringVar(value="")

        self.periodic_table_buttons = []

    # ========================================================
    # MAIN UI
    # ========================================================

    def build_ui(self):

        # ----------------------------------------------------
        # ROOT CONTAINER
        # ----------------------------------------------------

        main = ttk.Frame(
            self.root,
            style="Main.TFrame",
            padding=(20, 18, 20, 10)
        )
        main.pack(fill=tk.BOTH, expand=True)

        # ----------------------------------------------------
        # HEADER
        # ----------------------------------------------------

        header = ttk.Frame(main, style="Main.TFrame")
        header.pack(fill=tk.X, pady=(0, 15))

        title = ttk.Label(
            header,
            text="⚛ BẢNG TUẦN HOÀN NGUYÊN TỐ",
            style="Title.TLabel"
        )
        title.pack(anchor="w")

        subtitle = ttk.Label(
            header,
            text="Khám phá thông tin chi tiết của 118 nguyên tố hóa học",
            style="Subtitle.TLabel"
        )
        subtitle.pack(anchor="w", pady=(3, 0))

        # ----------------------------------------------------
        # SEARCH BAR
        # ----------------------------------------------------

        search_frame = ttk.Frame(main, style="Card.TFrame", padding=12)
        search_frame.pack(fill=tk.X, pady=(0, 12))

        search_title = tk.Label(
            search_frame,
            text="🔎 Tìm nguyên tố",
            font=("Segoe UI", 10, "bold"),
            bg=BG_PANEL,
            fg=TEXT_PRIMARY
        )
        search_title.pack(side=tk.LEFT, padx=(0, 10))

        self.search_entry = ttk.Entry(
            search_frame,
            textvariable=self.search_var,
            style="Search.TEntry"
        )
        self.search_entry.pack(
            side=tk.LEFT,
            fill=tk.X,
            expand=True
        )

        self.search_entry.bind(
            "<Return>",
            self.search_element
        )

        self.search_entry.bind(
            "<KeyRelease>",
            self.live_search
        )

        clear_btn = tk.Button(
            search_frame,
            text="✕",
            command=self.clear_search,
            font=("Segoe UI", 10, "bold"),
            bg="#E5E7EB",
            fg=TEXT_PRIMARY,
            relief="flat",
            cursor="hand2",
            padx=12,
            pady=6
        )
        clear_btn.pack(side=tk.LEFT, padx=(8, 0))

        # ----------------------------------------------------
        # CONTENT
        # ----------------------------------------------------

        content = ttk.Panedwindow(
            main,
            orient=tk.HORIZONTAL
        )
        content.pack(fill=tk.BOTH, expand=True)

        # ====================================================
        # LEFT PANEL
        # ====================================================

        left_container = ttk.Frame(
            content,
            style="Card.TFrame",
            padding=15
        )

        content.add(
            left_container,
            weight=4
        )

        left_header = ttk.Frame(
            left_container,
            style="Card.TFrame"
        )
        left_header.pack(fill=tk.X, pady=(0, 10))

        table_title = ttk.Label(
            left_header,
            text="Bảng tuần hoàn",
            style="Section.TLabel"
        )
        table_title.pack(side=tk.LEFT)

        self.element_count_label = tk.Label(
            left_header,
            text="118 nguyên tố",
            font=("Segoe UI", 9),
            bg=BG_PANEL,
            fg=TEXT_SECONDARY
        )
        self.element_count_label.pack(side=tk.RIGHT)

        # Legend

        legend = tk.Frame(
            left_container,
            bg=BG_PANEL
        )
        legend.pack(
            fill=tk.X,
            pady=(0, 10)
        )

        for info in BLOCK_COLORS.values():

            item = tk.Frame(
                legend,
                bg=BG_PANEL
            )
            item.pack(
                side=tk.LEFT,
                padx=(0, 15)
            )

            color_box = tk.Label(
                item,
                bg=info["bg"],
                width=2,
                height=1,
                relief="solid",
                bd=1
            )
            color_box.pack(side=tk.LEFT, padx=(0, 5))

            text = tk.Label(
                item,
                text=info["name"],
                font=("Segoe UI", 8),
                bg=BG_PANEL,
                fg=TEXT_SECONDARY
            )
            text.pack(side=tk.LEFT)

        # ----------------------------------------------------
        # TABLE WRAPPER
        # ----------------------------------------------------

        table_wrapper = tk.Frame(
            left_container,
            bg=BG_PANEL
        )
        table_wrapper.pack(
            fill=tk.BOTH,
            expand=True
        )

        self.table_canvas = tk.Canvas(
            table_wrapper,
            bg=BG_PANEL,
            highlightthickness=0
        )
        self.table_canvas.pack(
            fill=tk.BOTH,
            expand=True
        )

        # ====================================================
        # RIGHT PANEL
        # ====================================================

        right_container = ttk.Frame(
            content,
            style="Card.TFrame",
            padding=20
        )

        content.add(
            right_container,
            weight=2
        )

        # ----------------------------------------------------
        # ELEMENT CARD
        # ----------------------------------------------------

        self.element_card = tk.Frame(
            right_container,
            bg="#F8FAFC",
            highlightbackground=BORDER,
            highlightthickness=1
        )
        self.element_card.pack(
            fill=tk.X,
            pady=(0, 15)
        )

        self.big_symbol = tk.Label(
            self.element_card,
            textvariable=self.header_symbol,
            font=("Segoe UI", 32, "bold"),
            bg="#F8FAFC",
            fg=ACCENT
        )
        self.big_symbol.pack(
            pady=(14, 0)
        )

        self.big_name = tk.Label(
            self.element_card,
            textvariable=self.header_name,
            font=("Segoe UI", 13, "bold"),
            bg="#F8FAFC",
            fg=TEXT_PRIMARY
        )
        self.big_name.pack()

        self.big_number = tk.Label(
            self.element_card,
            textvariable=self.header_number,
            font=("Segoe UI", 9),
            bg="#F8FAFC",
            fg=TEXT_SECONDARY
        )
        self.big_number.pack(
            pady=(2, 12)
        )

        # ----------------------------------------------------
        # DETAIL TITLE
        # ----------------------------------------------------

        details_title = ttk.Label(
            right_container,
            text="Thông số chi tiết",
            style="Section.TLabel"
        )
        details_title.pack(
            anchor="w",
            pady=(0, 10)
        )

        # ----------------------------------------------------
        # DETAILS SCROLLABLE
        # ----------------------------------------------------

        details_canvas = tk.Canvas(
            right_container,
            bg=BG_PANEL,
            highlightthickness=0
        )
        details_canvas.pack(
            fill=tk.BOTH,
            expand=True
        )

        self.details_frame = tk.Frame(
            details_canvas,
            bg=BG_PANEL
        )

        details_window = details_canvas.create_window(
            (0, 0),
            window=self.details_frame,
            anchor="nw"
        )

        def configure_details(event):
            details_canvas.itemconfigure(
                details_window,
                width=event.width
            )

        details_canvas.bind(
            "<Configure>",
            configure_details
        )

        # ----------------------------------------------------
        # PROPERTY GROUP
        # ----------------------------------------------------

        self.add_detail_group(
            "Thông tin cơ bản",
            [
                ("Ký hiệu", "symbol"),
                ("Tên nguyên tố", "name"),
                ("Số hiệu nguyên tử", "atomic_number"),
                ("Nguyên tử khối", "atomic_weight"),
            ]
        )

        self.add_detail_group(
            "Vị trí trong bảng tuần hoàn",
            [
                ("Chu kỳ", "period"),
                ("Nhóm", "group_id"),
                ("Khối", "block"),
            ]
        )

        self.add_detail_group(
            "Tính chất vật lý",
            [
                ("Bán kính nguyên tử", "atomic_radius"),
                ("Khối lượng riêng", "density"),
                ("Nhiệt độ nóng chảy", "melting_point"),
                ("Nhiệt độ sôi", "boiling_point"),
            ]
        )

        self.add_detail_group(
            "Cấu trúc nguyên tử",
            [
                ("Cấu hình Electron", "electronic_configuration"),
            ]
        )

        # ----------------------------------------------------
        # STATUS BAR
        # ----------------------------------------------------

        status = ttk.Label(
            main,
            textvariable=self.status_var,
            style="Status.TLabel",
            anchor="w",
            padding=(10, 7)
        )
        status.pack(
            fill=tk.X,
            pady=(10, 0)
        )

    # ========================================================
    # DETAIL GROUP
    # ========================================================

    def add_detail_group(self, title, properties):

        group = tk.Frame(
            self.details_frame,
            bg=BG_PANEL
        )
        group.pack(
            fill=tk.X,
            pady=(0, 14)
        )

        tk.Label(
            group,
            text=title,
            font=("Segoe UI", 9, "bold"),
            bg=BG_PANEL,
            fg=ACCENT
        ).pack(
            anchor="w",
            pady=(0, 5)
        )

        for label_text, key in properties:

            row = tk.Frame(
                group,
                bg=BG_PANEL
            )
            row.pack(
                fill=tk.X,
                pady=3
            )

            tk.Label(
                row,
                text=label_text,
                font=("Segoe UI", 8),
                bg=BG_PANEL,
                fg=TEXT_SECONDARY,
                anchor="w"
            ).pack(
                side=tk.LEFT
            )

            tk.Label(
                row,
                textvariable=self.detail_vars[key],
                font=("Segoe UI", 9, "bold"),
                bg=BG_PANEL,
                fg=TEXT_PRIMARY,
                anchor="e",
                justify="right",
                wraplength=220
            ).pack(
                side=tk.RIGHT,
                fill=tk.X,
                expand=True
            )

    # ========================================================
    # PERIODIC TABLE
    # ========================================================

    def build_periodic_table(self):

        # Clear

        for widget in self.table_canvas.winfo_children():
            widget.destroy()

        # Tk Canvas inner frame

        table_frame = tk.Frame(
            self.table_canvas,
            bg=BG_PANEL
        )

        window_id = self.table_canvas.create_window(
            (0, 0),
            window=table_frame,
            anchor="nw"
        )

        self.table_canvas.bind(
            "<Configure>",
            lambda event:
                self.table_canvas.itemconfigure(
                    window_id,
                    width=event.width
                )
        )

        # 18 columns
        for col in range(1, 19):
            table_frame.grid_columnconfigure(
                col,
                weight=1,
                uniform="periodic"
            )

        # 10 rows
        for row in range(1, 11):
            table_frame.grid_rowconfigure(
                row,
                weight=1,
                uniform="periodic"
            )

        for _, row in self.df.iterrows():

            symbol = str(row["symbol"])

            try:
                x = int(row["x"])
                y = int(row["y"])
            except (TypeError, ValueError, KeyError):
                continue

            if x < 1 or x > 18 or y < 1 or y > 10:
                continue

            block_value = row.get("block", None)
            if block_value is None or str(block_value).lower() == "nan":
                try:
                    block_value = getattr(self.elements.get(symbol.upper()), "block", "s")
                except (AttributeError, TypeError):
                    block_value = "s"

            block = str(block_value).lower()
            colors = BLOCK_COLORS.get(block, DEFAULT_BLOCK)

            atomic_number = row.get("atomic_number", "")
            try:
                atomic_number = int(atomic_number)
            except (TypeError, ValueError):
                atomic_number = ""

            button = tk.Button(
                table_frame,
                text=f"{atomic_number}\n{symbol}",
                font=("Segoe UI", 9, "bold"),
                bg=colors["bg"],
                fg=TEXT_PRIMARY,
                activebackground=colors["active"],
                activeforeground=TEXT_PRIMARY,
                relief="flat",
                bd=0,
                highlightthickness=1,
                highlightbackground="#D1D5DB",
                highlightcolor=ACCENT,
                cursor="hand2",
                command=lambda s=symbol:
                    self.show_element_details(s)
            )

            button.grid(
                row=y,
                column=x,
                padx=2,
                pady=2,
                sticky="nsew"
            )

            # Tooltip-ish hover

            button.bind(
                "<Enter>",
                lambda event, b=button, c=colors:
                    self.on_hover_enter(b, c)
            )

            button.bind(
                "<Leave>",
                lambda event, b=button, c=colors:
                    self.on_hover_leave(b, c)
            )

            self.buttons[symbol.upper()] = button

        table_frame.update_idletasks()

        self.table_canvas.configure(
            scrollregion=self.table_canvas.bbox("all")
        )

    # ========================================================
    # HOVER
    # ========================================================

    def on_hover_enter(self, button, colors):

        if button is not self.buttons.get(
            self.selected_symbol
        ):
            button.configure(
                bg=colors["active"]
            )

    def on_hover_leave(self, button, colors):

        selected_button = self.buttons.get(
            self.selected_symbol
        )

        if button is not selected_button:
            button.configure(
                bg=colors["bg"]
            )

    # ========================================================
    # SHOW ELEMENT
    # ========================================================

    def show_element_details(self, symbol):

        symbol = symbol.upper()

        try:
            elem = self.elements[symbol]
        except KeyError:
            return

        # Restore old selected button

        if self.selected_symbol:

            old_button = self.buttons.get(
                self.selected_symbol
            )

            if old_button:

                old_elem = self.elements.get(
                    self.selected_symbol
                )

                if old_elem:

                    block = str(
                        getattr(
                            old_elem,
                            "block",
                            "s"
                        )
                    ).lower()

                    colors = BLOCK_COLORS.get(
                        block,
                        DEFAULT_BLOCK
                    )

                    old_button.configure(
                        bg=colors["bg"],
                        highlightbackground="#D1D5DB"
                    )

        # New selected

        self.selected_symbol = symbol

        selected_button = self.buttons.get(symbol)

        if selected_button:

            selected_button.configure(
                bg=ACCENT,
                fg="white",
                highlightbackground=ACCENT
            )

        # Header

        self.header_symbol.set(
            getattr(elem, "symbol", "-")
        )

        self.header_name.set(
            getattr(elem, "name", "-")
        )

        self.header_number.set(
            f"Số hiệu nguyên tử: {getattr(elem, 'atomic_number', '-')}"
        )

        # Details

        for key in self.detail_vars:

            value = getattr(
                elem,
                key,
                None
            )

            self.detail_vars[key].set(
                self.format_value(value)
            )

        self.status_var.set(
            f"Đang xem: {elem.name} ({elem.symbol})"
        )

    # ========================================================
    # FORMAT VALUE
    # ========================================================

    @staticmethod
    def format_value(value):

        if value is None or value == "":
            return "Không có dữ liệu"

        if isinstance(value, float):

            if value != value:
                return "Không có dữ liệu"

            return f"{value:.6g}"

        return str(value)

    # ========================================================
    # SEARCH
    # ========================================================

    def live_search(self, event=None):

        text = self.search_var.get().strip()

        if not text:
            self.status_var.set(
                "Nhập ký hiệu, tên hoặc số hiệu nguyên tử"
            )
            return

        self.perform_search(text)

    def search_element(self, event=None):

        text = self.search_var.get().strip()

        if not text:
            return

        self.perform_search(text)

    def perform_search(self, text):

        query = text.lower()

        # 1. Symbol

        for symbol, elem in self.elements.items():

            if symbol.lower() == query:
                self.show_element_details(symbol)
                return

        # 2. Atomic number

        if query.isdigit():

            number = int(query)

            for symbol, elem in self.elements.items():

                if getattr(
                    elem,
                    "atomic_number",
                    None
                ) == number:

                    self.show_element_details(symbol)
                    return

        # 3. Name

        for symbol, elem in self.elements.items():

            name = str(
                getattr(
                    elem,
                    "name",
                    ""
                )
            ).lower()

            if query in name:
                self.show_element_details(symbol)
                return

        self.status_var.set(
            f"Không tìm thấy nguyên tố: {text}"
        )

    def clear_search(self):

        self.search_var.set("")

        self.status_var.set(
            "Đã xóa tìm kiếm"
        )

    # ========================================================
    # WELCOME
    # ========================================================

    def show_welcome(self):

        self.header_symbol.set("⚛")
        self.header_name.set("Chưa chọn nguyên tố")
        self.header_number.set(
            "Bấm vào một nguyên tố để xem thông tin"
        )

        for key in self.detail_vars:
            self.detail_vars[key].set("-")

        self.status_var.set(
            "Chọn một nguyên tố trên bảng tuần hoàn"
        )


# ============================================================
# MAIN
# ============================================================

def main():

    root = tk.Tk()

    PeriodicTableApp(root)

    root.mainloop()


if __name__ == "__main__":
    main()