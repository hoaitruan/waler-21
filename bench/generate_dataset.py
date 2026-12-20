"""Generate a reproducible 44-screenshot OCR benchmark dataset with ground truth."""

from __future__ import annotations

import io
import json
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

DATASET_DIR = Path(__file__).resolve().parent / "dataset"
FONTS_DIR = Path("C:/Windows/Fonts")

FONT_MAP = {
    "arial": "arial.ttf",
    "times": "times.ttf",
    "tahoma": "tahoma.ttf",
    "calibri": "calibri.ttf",
    "segoe": "segoeui.ttf",
    "verdana": "verdana.ttf",
    "cambria": "cambria.ttc",
    "consolas": "consola.ttf",
}


def load_font(name: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    fname = FONT_MAP.get(name, "arial.ttf")
    path = FONTS_DIR / fname
    if path.exists():
        try:
            return ImageFont.truetype(str(path), size)
        except OSError:
            pass
    for fallback in ("arial.ttf", "segoeui.ttf", "tahoma.ttf"):
        fp = FONTS_DIR / fallback
        if fp.exists():
            return ImageFont.truetype(str(fp), size)
    return ImageFont.load_default()


def render_text_card(
    lines: list[str],
    *,
    font_name: str = "segoe",
    font_size: int = 24,
    bg: tuple[int, int, int] = (255, 255, 255),
    fg: tuple[int, int, int] = (20, 20, 20),
    padding: int = 28,
    line_spacing: int = 10,
    jpeg_quality: int | None = None,
    noise_std: float = 0.0,
    blur_radius: float = 0.0,
    gradient_bg: bool = False,
    outline: bool = False,
) -> Image.Image:
    font = load_font(font_name, font_size)
    dummy = Image.new("RGB", (10, 10))
    draw = ImageDraw.Draw(dummy)
    widths = []
    heights = []
    for ln in lines:
        bbox = draw.textbbox((0, 0), ln or "Ag", font=font)
        widths.append(bbox[2] - bbox[0])
        heights.append(max(font_size, bbox[3] - bbox[1]))

    w = max(220, max(widths, default=200) + padding * 2)
    h = max(60, sum(heights) + line_spacing * max(0, len(lines) - 1) + padding * 2)

    if gradient_bg:
        arr = np.zeros((h, w, 3), dtype=np.uint8)
        for y in range(h):
            t = y / max(1, h - 1)
            c = [
                int(bg[0] * (1 - t) + min(255, bg[0] + 45) * t),
                int(bg[1] * (1 - t) + min(255, bg[1] + 25) * t),
                int(bg[2] * (1 - t) + max(0, bg[2] - 20) * t),
            ]
            arr[y, :, :] = c
        rng = np.random.default_rng(42)
        arr = np.clip(arr.astype(np.int16) + rng.integers(-10, 11, arr.shape), 0, 255).astype(np.uint8)
        img = Image.fromarray(arr, mode="RGB")
    else:
        img = Image.new("RGB", (w, h), color=bg)

    draw = ImageDraw.Draw(img)
    y = padding
    for ln, lh in zip(lines, heights):
        if outline:
            for dx in (-2, -1, 0, 1, 2):
                for dy in (-2, -1, 0, 1, 2):
                    if dx or dy:
                        draw.text((padding + dx, y + dy), ln, fill=(0, 0, 0), font=font)
        draw.text((padding, y), ln, fill=fg, font=font)
        y += lh + line_spacing

    if noise_std > 0:
        rng = np.random.default_rng(123)
        arr = np.array(img, dtype=np.float32)
        arr += rng.normal(0, noise_std, arr.shape)
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")

    if blur_radius > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))

    if jpeg_quality is not None:
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=jpeg_quality)
        buf.seek(0)
        img = Image.open(buf).convert("RGB")
    return img


def render_table_card(
    headers: list[str],
    rows: list[list[str]],
    *,
    font_name: str = "segoe",
    font_size: int = 20,
    bg: tuple[int, int, int] = (255, 255, 255),
    fg: tuple[int, int, int] = (20, 20, 20),
) -> Image.Image:
    font = load_font(font_name, font_size)
    col_w = 210
    row_h = 44
    pad = 24
    w = pad * 2 + col_w * len(headers)
    h = pad * 2 + row_h * (len(rows) + 1)
    img = Image.new("RGB", (w, h), color=bg)
    draw = ImageDraw.Draw(img)
    all_rows = [headers] + rows
    for r_idx, row in enumerate(all_rows):
        y = pad + r_idx * row_h
        if r_idx == 0:
            draw.rectangle([pad, y, w - pad, y + row_h], fill=(235, 240, 248))
        draw.line([pad, y, w - pad, y], fill=(180, 185, 195), width=1)
        for c_idx, cell in enumerate(row):
            x = pad + c_idx * col_w + 10
            draw.text((x, y + 10), cell, fill=fg, font=font)
    draw.line([pad, h - pad, w - pad, h - pad], fill=(180, 185, 195), width=1)
    return img


def build_cases() -> list[dict]:
    return [
        # --- Vietnamese Light (8) ---
        {
            "id": "vi_light_01_arial",
            "category": "vi_light",
            "lines": [
                "Cộng hòa xã hội chủ nghĩa Việt Nam",
                "Độc lập - Tự do - Hạnh phúc",
            ],
            "kwargs": {"font_name": "arial", "font_size": 26},
        },
        {
            "id": "vi_light_02_times",
            "category": "vi_light",
            "lines": [
                "Nguyễn Thị Minh Khai, phường Bến Nghé, Quận 1, TP. Hồ Chí Minh.",
                "Số điện thoại: 0903 456 789 - Email: minhkhai@congty.vn",
            ],
            "kwargs": {"font_name": "times", "font_size": 24},
        },
        {
            "id": "vi_light_03_tahoma",
            "category": "vi_light",
            "lines": [
                "Kiểm tra đầy đủ thanh điệu: ma, mà, má, mả, mã, mạ.",
                "Nguyên âm móc và mũ: ă, â, ê, ô, ơ, ư, đ và chữ hoa Ă Â Ê Ô Ơ Ư Đ.",
            ],
            "kwargs": {"font_name": "tahoma", "font_size": 23},
        },
        {
            "id": "vi_light_04_calibri",
            "category": "vi_light",
            "lines": [
                "Báo cáo tổng kết quý IV năm 2026 về hiệu suất xử lý ngôn ngữ.",
                "Tỷ lệ nhận diện chính xác dấu hỏi và dấu ngã đạt trên 98%.",
            ],
            "kwargs": {"font_name": "calibri", "font_size": 25},
        },
        {
            "id": "vi_light_05_segoe",
            "category": "vi_light",
            "lines": [
                "Hướng dẫn sử dụng công cụ chụp màn hình và chuyển ảnh thành văn bản.",
                "Nhấn phím Print Screen để khoanh vùng nội dung cần sao chép.",
            ],
            "kwargs": {"font_name": "segoe", "font_size": 22},
        },
        {
            "id": "vi_light_06_verdana",
            "category": "vi_light",
            "lines": [
                "Những thử thách lớn nhất khi nhận dạng tiếng Việt là dấu hỏi và dấu nặng.",
                "Ví dụ: để và đề, của và cửa, nghĩ và nghỉ, kỹ thuật và kỷ luật.",
            ],
            "kwargs": {"font_name": "verdana", "font_size": 20},
        },
        {
            "id": "vi_light_07_cambria",
            "category": "vi_light",
            "lines": [
                "Trăm năm trong cõi người ta,",
                "Chữ tài chữ mệnh khéo là ghét nhau.",
            ],
            "kwargs": {"font_name": "cambria", "font_size": 26},
        },
        {
            "id": "vi_light_08_consolas",
            "category": "vi_light",
            "lines": [
                "Mã đơn hàng: DH-2026-88412 | Tổng tiền: 1.450.000 VNĐ",
                "Trạng thái: Đã thanh toán chuyển khoản thành công.",
            ],
            "kwargs": {"font_name": "consolas", "font_size": 21},
        },
        # --- Vietnamese Dark (6) ---
        {
            "id": "vi_dark_01_vscode",
            "category": "vi_dark",
            "lines": [
                "Hệ thống hoạt động hoàn toàn ngoại tuyến, không gửi dữ liệu ra ngoài.",
                "Mọi cấu hình và lịch sử đều được lưu trong thư mục dự án.",
            ],
            "kwargs": {"font_name": "segoe", "font_size": 23, "bg": (30, 30, 30), "fg": (220, 220, 220)},
        },
        {
            "id": "vi_dark_02_discord",
            "category": "vi_dark",
            "lines": [
                "Chiều nay họp nhóm lúc 14h30 tại phòng họp tầng 5 nhé mọi người.",
                "Nhớ mang theo tài liệu thiết kế và kết quả đo hiệu năng.",
            ],
            "kwargs": {"font_name": "segoe", "font_size": 21, "bg": (49, 51, 56), "fg": (219, 222, 225)},
        },
        {
            "id": "vi_dark_03_browser",
            "category": "vi_dark",
            "lines": [
                "Cảnh báo bảo mật: Không chia sẻ khóa API lên kho lưu trữ công khai.",
                "Hãy sử dụng biến môi trường hoặc tệp cấu hình cục bộ.",
            ],
            "kwargs": {"font_name": "arial", "font_size": 22, "bg": (18, 22, 31), "fg": (241, 245, 249)},
        },
        {
            "id": "vi_dark_04_terminal",
            "category": "vi_dark",
            "lines": [
                "Đang kiểm tra mã băm SHA-256 của mô hình nhận diện...",
                "Hoàn tất: 8 tệp hợp lệ, sẵn sàng khởi chạy.",
            ],
            "kwargs": {"font_name": "consolas", "font_size": 20, "bg": (12, 12, 12), "fg": (74, 222, 128)},
        },
        {
            "id": "vi_dark_05_amber",
            "category": "vi_dark",
            "lines": [
                "Lưu ý: Chữ nhỏ và độ tương phản thấp sẽ được phóng to tự động.",
            ],
            "kwargs": {"font_name": "tahoma", "font_size": 22, "bg": (24, 24, 27), "fg": (251, 191, 36)},
        },
        {
            "id": "vi_dark_06_serif",
            "category": "vi_dark",
            "lines": [
                "Văn học Việt Nam giàu hình ảnh và nhạc điệu tinh tế.",
                "Mỗi dấu thanh đều làm thay đổi hoàn toàn ý nghĩa của từ.",
            ],
            "kwargs": {"font_name": "times", "font_size": 24, "bg": (20, 24, 30), "fg": (235, 235, 240)},
        },
        # --- English (5) ---
        {
            "id": "en_01_paragraph",
            "category": "english",
            "lines": [
                "SnapText captures any region of your screen and copies recognized",
                "text directly to the clipboard in under one second on CPU.",
            ],
            "kwargs": {"font_name": "segoe", "font_size": 23},
        },
        {
            "id": "en_02_dark",
            "category": "english",
            "lines": [
                "Warning: Rebuilding offline requires both wheelhouse and models.",
                "Run scripts/doctor.ps1 to verify checksums and dependencies.",
            ],
            "kwargs": {"font_name": "arial", "font_size": 22, "bg": (25, 28, 36), "fg": (230, 235, 245)},
        },
        {
            "id": "en_03_serif",
            "category": "english",
            "lines": [
                "The quick brown fox jumps over the lazy dog near 12345.",
                "Pack my box with five dozen liquor jugs!",
            ],
            "kwargs": {"font_name": "times", "font_size": 24},
        },
        {
            "id": "en_04_ui_dialog",
            "category": "english",
            "lines": [
                "Connection timed out after 30 seconds (HTTP 504).",
                "Check your proxy settings and try again later.",
            ],
            "kwargs": {"font_name": "tahoma", "font_size": 20, "bg": (243, 244, 246), "fg": (31, 41, 55)},
        },
        {
            "id": "en_05_technical",
            "category": "english",
            "lines": [
                "ONNX Runtime supports CPUExecutionProvider and CUDAExecutionProvider.",
                "Latency target: p95 < 1000 ms for a standard paragraph.",
            ],
            "kwargs": {"font_name": "calibri", "font_size": 23},
        },
        # --- Mixed Vietnamese + English (6) ---
        {
            "id": "mixed_01_tech",
            "category": "mixed",
            "lines": [
                "Cài đặt Python 3.12 và chạy lệnh uv sync để tạo virtual environment.",
                "Toàn bộ models được xác thực bằng SHA-256 checksum.",
            ],
            "kwargs": {"font_name": "segoe", "font_size": 22},
        },
        {
            "id": "mixed_02_ui",
            "category": "mixed",
            "lines": [
                "Chế độ Capture Mode: Text, Join Lines, Table Markdown, Code, QR.",
                "Phím tắt mặc định: PrintScreen (có thể đổi trong Settings).",
            ],
            "kwargs": {"font_name": "arial", "font_size": 22},
        },
        {
            "id": "mixed_03_dark",
            "category": "mixed",
            "lines": [
                "Lỗi thường gặp: Windows Snipping Tool đang chiếm phím PrintScreen.",
                "Mở Settings -> Accessibility -> Keyboard để tắt tùy chọn này.",
            ],
            "kwargs": {"font_name": "segoe", "font_size": 22, "bg": (32, 34, 37), "fg": (236, 238, 241)},
        },
        {
            "id": "mixed_04_invoice",
            "category": "mixed",
            "lines": [
                "Sản phẩm: Laptop ASUS ROG Zephyrus G14 - Bảo hành 24 tháng",
                "Subtotal: 38.990.000 VND | VAT (10%): 3.899.000 VND",
            ],
            "kwargs": {"font_name": "tahoma", "font_size": 21},
        },
        {
            "id": "mixed_05_email",
            "category": "mixed",
            "lines": [
                "Chào team Engineering, mình đã đẩy bản release v1.2 lên GitHub.",
                "Mọi người review Pull Request #42 trước 17:00 hôm nay nhé!",
            ],
            "kwargs": {"font_name": "calibri", "font_size": 23},
        },
        {
            "id": "mixed_06_api",
            "category": "mixed",
            "lines": [
                "Endpoint POST /v1/ocr trả về JSON gồm text, confidence và bbox.",
                "Chuẩn hóa Unicode NFC giúp hiển thị đúng dấu tiếng Việt.",
            ],
            "kwargs": {"font_name": "consolas", "font_size": 20},
        },
        # --- Tiny UI Text (5) ---
        {
            "id": "tiny_01_vi_light",
            "category": "tiny_ui",
            "lines": ["Đã sao chép vào khay nhớ tạm (124 ms)"],
            "kwargs": {"font_name": "segoe", "font_size": 12, "padding": 10},
        },
        {
            "id": "tiny_02_vi_dark",
            "category": "tiny_ui",
            "lines": ["Tự động khởi động cùng Windows - Ngoại tuyến"],
            "kwargs": {"font_name": "segoe", "font_size": 12, "bg": (32, 32, 32), "fg": (230, 230, 230), "padding": 10},
        },
        {
            "id": "tiny_03_en_status",
            "category": "tiny_ui",
            "lines": ["Ln 42, Col 18   Spaces: 4   UTF-8   CRLF   Python 3.12"],
            "kwargs": {"font_name": "segoe", "font_size": 11, "bg": (0, 122, 204), "fg": (255, 255, 255), "padding": 8},
        },
        {
            "id": "tiny_04_mixed_badge",
            "category": "tiny_ui",
            "lines": ["Độ tin cậy thấp: nhấn Review để sửa lỗi"],
            "kwargs": {"font_name": "tahoma", "font_size": 13, "bg": (254, 243, 199), "fg": (146, 64, 14), "padding": 10},
        },
        {
            "id": "tiny_05_menu",
            "category": "tiny_ui",
            "lines": ["Chụp vùng màn hình", "Lịch sử gần đây", "Cài đặt hệ thống"],
            "kwargs": {"font_name": "segoe", "font_size": 13, "padding": 10, "line_spacing": 6},
        },
        # --- Low Contrast (4) ---
        {
            "id": "lowc_01_light_gray",
            "category": "low_contrast",
            "lines": ["Văn bản màu xám nhạt trên nền trắng rất khó đọc với OCR cũ."],
            "kwargs": {"font_name": "segoe", "font_size": 22, "bg": (248, 248, 248), "fg": (165, 165, 165)},
        },
        {
            "id": "lowc_02_dark_muted",
            "category": "low_contrast",
            "lines": ["Chữ xám mờ trên nền tối trong giao diện bảng điều khiển."],
            "kwargs": {"font_name": "arial", "font_size": 22, "bg": (38, 42, 48), "fg": (110, 118, 129)},
        },
        {
            "id": "lowc_03_cream",
            "category": "low_contrast",
            "lines": ["Thông báo bảo trì hệ thống từ 02:00 đến 04:00 sáng Chủ nhật."],
            "kwargs": {"font_name": "tahoma", "font_size": 22, "bg": (245, 240, 225), "fg": (160, 145, 120)},
        },
        {
            "id": "lowc_04_en_muted",
            "category": "low_contrast",
            "lines": ["Secondary caption text rendered at reduced opacity on slate."],
            "kwargs": {"font_name": "segoe", "font_size": 21, "bg": (240, 244, 248), "fg": (150, 165, 180)},
        },
        # --- Tables (3) ---
        {
            "id": "table_01_vi",
            "category": "table",
            "table": {
                "headers": ["Họ và tên", "Chức vụ", "Điểm"],
                "rows": [
                    ["Nguyễn Văn An", "Kỹ sư", "9.5"],
                    ["Trần Thị Bích", "Thiết kế", "9.0"],
                ],
            },
        },
        {
            "id": "table_02_en",
            "category": "table",
            "table": {
                "headers": ["Engine", "CER", "Latency"],
                "rows": [
                    ["PP-OCRv5-vi", "1.2%", "140 ms"],
                    ["Tesseract", "4.8%", "220 ms"],
                ],
            },
        },
        {
            "id": "table_03_mixed",
            "category": "table",
            "table": {
                "headers": ["Mã SP", "Tên sản phẩm", "Giá bán"],
                "rows": [
                    ["SP01", "Bàn phím cơ", "1.250.000"],
                    ["SP02", "Chuột không dây", "650.000"],
                ],
            },
        },
        # --- Code (3) ---
        {
            "id": "code_01_python",
            "category": "code",
            "lines": [
                "def chuan_hoa(text: str) -> str:",
                "    return unicodedata.normalize('NFC', text)",
            ],
            "kwargs": {"font_name": "consolas", "font_size": 20, "bg": (30, 30, 30), "fg": (212, 212, 212)},
        },
        {
            "id": "code_02_ts",
            "category": "code",
            "lines": [
                "const total = items.reduce((a, b) => a + b.price, 0);",
                "console.log('Total:', total);",
            ],
            "kwargs": {"font_name": "consolas", "font_size": 20, "bg": (250, 250, 250), "fg": (30, 30, 30)},
        },
        {
            "id": "code_03_json",
            "category": "code",
            "lines": [
                '{"hotkey": "PrintScreen", "normalize_nfc": true}',
            ],
            "kwargs": {"font_name": "consolas", "font_size": 20, "bg": (24, 24, 27), "fg": (165, 243, 252)},
        },
        # --- Math (2) ---
        {
            "id": "math_01_quadratic",
            "category": "math",
            "lines": ["x = (-b +/- sqrt(b^2 - 4ac)) / (2a)"],
            "kwargs": {"font_name": "cambria", "font_size": 28},
        },
        {
            "id": "math_02_sum",
            "category": "math",
            "lines": ["f(x) = a_0 + a_1*x + a_2*x^2 = 0"],
            "kwargs": {"font_name": "cambria", "font_size": 28},
        },
        # --- Video Frames (2) ---
        {
            "id": "video_01_subtitle_vi",
            "category": "video_frame",
            "lines": ["Xin chào các bạn, hôm nay chúng ta cùng thử nghiệm OCR!"],
            "kwargs": {
                "font_name": "arial",
                "font_size": 26,
                "bg": (45, 70, 95),
                "fg": (255, 255, 255),
                "gradient_bg": True,
                "outline": True,
                "jpeg_quality": 65,
            },
        },
        {
            "id": "video_02_noisy_slide",
            "category": "video_frame",
            "lines": [
                "Bài giảng 04: Xử lý ảnh và nhận dạng ký tự quang học",
                "Độ phân giải thấp và nhiễu nén video 720p",
            ],
            "kwargs": {
                "font_name": "segoe",
                "font_size": 22,
                "bg": (25, 35, 55),
                "fg": (240, 244, 250),
                "gradient_bg": True,
                "noise_std": 6.0,
                "jpeg_quality": 55,
            },
        },
    ]


def main() -> None:
    random.seed(42)
    DATASET_DIR.mkdir(parents=True, exist_ok=True)
    cases = build_cases()
    meta = []
    for case in cases:
        cid = case["id"]
        cat = case["category"]
        if "table" in case:
            t = case["table"]
            img = render_table_card(t["headers"], t["rows"])
            gt_lines = [" ".join(t["headers"])] + [" ".join(r) for r in t["rows"]]
            gt_text = "\n".join(gt_lines)
        else:
            img = render_text_card(case["lines"], **case.get("kwargs", {}))
            gt_text = "\n".join(case["lines"])

        img_path = DATASET_DIR / f"{cid}.png"
        txt_path = DATASET_DIR / f"{cid}.txt"
        img.save(img_path, format="PNG")
        txt_path.write_text(gt_text, encoding="utf-8")
        meta.append({"id": cid, "category": cat, "image": img_path.name, "truth": txt_path.name})

    (DATASET_DIR / "metadata.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Generated {len(meta)} benchmark screenshots in {DATASET_DIR}")


if __name__ == "__main__":
    main()
