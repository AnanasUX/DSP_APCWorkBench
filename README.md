# ANX MVSilicon AI DSP Studio (`tool_eq_dsp.py`)

Công cụ tinh chỉnh DSP thông minh cho loa DIY 3-Way chạy chip **MVSilicon** (BPxx / DU56x / AP82x), hỗ trợ tự động nhận diện phần cứng qua USB HID / UART, phân tích âm học thùng loa bằng AI (kèm **Offline Acoustic Engine**), so sánh **A/B tức thì trên RAM** và xuất file `.INI` chuẩn **ACPWorkbench**.

---

## 1. Cấu trúc thư mục

| Thành phần | Mô tả |
| :--- | :--- |
| `tool_eq_dsp.py` | Ứng dụng chính (Python + `pywebview` Light Violet-Lavender Studio UI) |
| `ACPWorkbench.exe` | Phần mềm gốc cho **Mạch NS140ver2** (V2.39.9) |
| `ACPWorkbench_ns140.ini` | File mẫu `.ini` cho **Mạch NS140ver2** |
| `ACPWorkbench-ENG.pdf` | Tài liệu tham chiếu cho NS140ver2 |
| `ACPWorkbench_V2.44.2.exe` | Phần mềm gốc cho **Mạch T1plus** |
| `ACPWorkbench_t1_plus.ini` | File mẫu `.ini` cho **Mạch T1plus** |
| `a16577b54adf7ee8.pdf` | Tài liệu tham chiếu tiếng Việt cho T1plus |
| `HANDOFF_CONTEXT.md` | Quy tắc kỹ thuật & giao thức MVSilicon |

> **Lưu ý:** 2 file `.ini` trong thư mục chỉ dùng làm template khi xuất file `.ini`, **không** dùng làm cấu hình gốc của loa. Cấu hình gốc `[A]` luôn được đọc trực tiếp từ chip.

---

## 2. Tách biệt 2 Hồ sơ phần cứng

1. **Mạch T1plus (`ACPWorkbench_V2.44.2.exe`)**
   - Nhánh FW: `>= 2.40.0` hoặc `< 2.26.0`
   - Fixed-Point EQ (`0xA7`, `0xA8`), DRC `2-Band Butterworth bậc 1 + Full Band`, Exciter từ `1000Hz`.
   - Không gửi các khối `0x92`, `0x98`, `0x9C`, `0xA2/0xA3`, `0xBD-C0`.
2. **Mạch NS140ver2 (`ACPWorkbench.exe` V2.39.9)**
   - Nhánh FW: `2.26.0` – `2.39.x`
   - Đủ 22 khối: Floating-Point EQ, DRC `3-Band LR4 + Full Band`, Exciter từ `300Hz`.
   - Tự động ép tắt `0x9B` (MVBass Classic) và khóa tắt `0xAF` (EQ_DRC).

---

## 3. Cài đặt & Chạy trên PC (Windows)

```bash
pip install pywebview requests pyserial hidapi
python tool_eq_dsp.py
```

### Cấu hình API Key (tùy chọn)
Không lưu API Key trực tiếp trong mã nguồn. Có thể thiết lập qua biến môi trường hoặc nhập trực tiếp trên giao diện:

```powershell
$env:CODEX_API_KEY="your_codex_key"
$env:GEMINI_API_KEY="your_gemini_key"
python tool_eq_dsp.py
```

Nếu không có mạng hoặc API timeout, hệ thống tự động chuyển sang **Offline Acoustic Engine** để không làm gián đoạn quy trình.

---

## 4. Quy trình sử dụng

1. **Cắm loa (USB HID / UART 115200bps)** -> Tool tự nhận diện mạch (`T1plus` / `NS140ver2`) qua gói bắt tay `0x00` (`A5 5A 00 00 16`), đồng bộ `DAC0 Mode` và đọc cấu hình gốc từ chip.
2. **Bước 1 (Phân tích):** Nhập kích thước thùng, củ loa 3-Way, mong muốn chất âm -> bấm **`Bước 1: Phân tích`** hoặc **`⚡ Thực hiện yêu cầu (Từng bước)`**.
3. **Bước 2 (Xác nhận):** Kiểm tra bảng `Audio Module`, `Pre-EQ 0xA7`, `Out-EQ 0xA8`, `DRC & Các khối hiệu ứng` -> bấm **`Bước 2: Xác nhận`**.
4. **Bước 3 (Thử RAM & So sánh A/B):** Bấm **`Bước 3: Thử RAM`** (tự động sao lưu bản gốc ra `backups/*.json` trước khi ghi RAM). Dùng 2 nút **`[A] Bản gốc chip`** và **`[B] Bản mới (AI)`** để nghe so sánh trực tiếp trên RAM.
5. **Bước 4 (Lưu trữ):** Chọn **`Bước 4A: Lưu .INI`** hoặc **`Bước 4B: Lưu Flash`** (`0xFD`). Có thể dùng **`Xuất .INI gốc`** để lưu lại cấu hình gốc đang nằm trên chip.
