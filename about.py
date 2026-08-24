import tkinter as tk
from ui.theme import get_theme


def show_ui(parent):
    theme = get_theme()
    bg_color = theme.bg_main
    card_bg = theme.bg_card
    primary_color = theme.accent
    text_muted = theme.fg_muted
    border_color = theme.border

    parent.configure(bg=bg_color)

    # Thẻ chứa nội dung chính (Card Container)
    card = tk.Frame(
        parent,
        bg=card_bg,
        highlightbackground=border_color,
        highlightthickness=1,
    )
    card.pack(fill="both", expand=True, padx=20, pady=20)

    # 1. Tiêu đề chào mừng
    title_label = tk.Label(
        card,
        text="Chào mừng bạn - Người dùng thân thiện!",
        font=("Segoe UI", 13, "bold"),
        fg=primary_color,
        bg=card_bg,
        anchor="w",
    )
    title_label.pack(fill="x", padx=20, pady=(20, 8))

    # Đường phân cách mảnh
    divider = tk.Frame(card, bg=border_color, height=1)
    divider.pack(fill="x", padx=20, pady=(0, 15))

    # 2. Nội dung thông điệp (Đã tinh chỉnh văn phong)
    message = (
        "Cảm ơn bạn đã lựa chọn trải nghiệm sản phẩm của chúng tôi. "
        "Ứng dụng được xây dựng với mục tiêu mang đến cho bạn những tính năng tối ưu "
        "và tiện lợi nhất.\n\n"
        "Mọi phản hồi, góp ý hay yêu cầu hỗ trợ từ bạn đều là động lực quý giá giúp "
        "chúng tôi tiếp tục hoàn thiện hơn mỗi ngày. Đừng ngần ngại liên hệ khi cần nhé!"
    )

    body_label = tk.Label(
        card,
        text=message,
        font=("Segoe UI", 10),
        fg=text_muted,
        bg=card_bg,
        justify="left",
        wraplength=420,
        anchor="w",
    )
    body_label.pack(fill="x", padx=20, pady=(0, 15))

    # 3. Chân trang / Chữ ký
    footer_frame = tk.Frame(card, bg=theme.bg_input)
    footer_frame.pack(fill="x", side="bottom")

    footer_label = tk.Label(
        footer_frame,
        text="Trân trọng,\nĐội ngũ phát triển — Tập thể 2026DHKTMT01",
        font=("Segoe UI", 9, "italic"),
        fg=theme.fg_muted,
        bg=theme.bg_input,
        justify="right",
        anchor="e",
    )
    footer_label.pack(fill="x", padx=20, pady=12)


# Mã chạy thử nghiệm cửa sổ hoàn chỉnh
if __name__ == "__main__":
    root = tk.Tk()
    root.title("Giới thiệu ứng dụng")
    root.geometry("500x360")

    show_ui(root)

    root.mainloop()