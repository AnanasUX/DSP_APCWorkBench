# HANDOFF CONTEXT: ANX MVSilicon AI DSP Tuner (`tool_eq_dsp.py`)

## 1. Cấu trúc thư mục hiện tại (`Dsp_ACPWorkbench`)
- `ACPWorkbench.exe`: Phần mềm gốc cho **Mạch NS140ver2** (V2.39.9).
- `ACPWorkbench_ns140.ini`: File cấu hình `.ini` mặc định cho **Mạch NS140ver2**.
- `ACPWorkbench-ENG.pdf`: Tài liệu tham chiếu cho `ACPWorkbench.exe` (NS140ver2).
- `ACPWorkbench_V2.44.2.exe`: Phần mềm gốc cho **Mạch T1plus**.
- `ACPWorkbench_t1_plus.ini`: File cấu hình `.ini` mặc định cho **Mạch T1plus**.
- `a16577b54adf7ee8.pdf`: Tài liệu tham chiếu tiếng Việt cho `ACPWorkbench_V2.44.2.exe` (T1plus).
- `tool_eq_dsp.py`: Mã nguồn chính Python Tkinter GUI (cần đảm bảo nằm cùng thư mục này).
- Các file dữ liệu tự sinh khi chạy: `board_signatures.json`, `custom_boards.json`, `speaker_presets.json`, thư mục `backups/`.

## 2. Mục tiêu dự án
Phát triển công cụ Python GUI (`tool_eq_dsp.py`) tinh chỉnh DSP thông minh cho loa DIY 3-way chạy chip **MVSilicon** (BPxx/DU56x/AP82x):
- Tự động dò cổng USB HID / UART COM (115200bps) qua gói bắt tay `0x00` (`A5 5A 00 00 16`).
- Tự động nhận diện phần cứng (**T1plus** vs **NS140ver2**) theo Firmware và lưu chữ ký tự học (`board_signatures.json`).
- Tích hợp tính toán âm học thùng loa (sóng đứng, Baffle Step, HPF bảo vệ Bass, T/S củ loa B&O 2-coil, Pioneer 6Ω, Bombox 4).
- Hỗ trợ phân tích bằng AI (Codex / Gemini API) kèm **Offline Acoustic Engine** nội bộ (chống timeout).
- Hỗ trợ thêm mạch mới (`custom_boards.json`) và quản lý thư viện Preset loa có sẵn (`speaker_presets.json`).

## 3. Giao thức MVSilicon (Protocol V2.39.3)
- Khung lệnh: `A5 5A [CTRL] [LEN] [DATA...] 16` (Little-Endian, không CRC16).
- Đọc toàn bộ tham số 1 khối: `A5 5A [CTRL] 00 16` -> Chip trả về `A5 5A [CTRL] [LEN] FF [DATA...] 16`.
- Đọc tải CPU (MCPS) & RAM (KB): `0x02` (`A5 5A 02 00 16`).
- Lưu cứng vào Flash: `0xFD` (`A5 5A FD 00 16`).
- Quy đổi số học:
  - EQ Gain (`0xA7`, `0xA8`): `Q8.8` (`gain_db * 256`, signed int16).
  - EQ Q-factor: `Q6.10` (`q * 1024`, uint16).
  - Volume / Gain (`0x09`, `0x0A`, `0xB1`, `0xBD-C0`, DRC pregain): `Q3.12` (`4096 * 10^(dB/20)`, max `0x3FFF`).
  - Threshold (DRC / NS / LLC): `dB * 100` (signed int16).

## 4. Tách biệt 2 Hồ sơ phần cứng (BẮT BUỘC TUÂN THỦ)
1. **Mạch T1plus (`ACPWorkbench_V2.44.2.exe` — theo `a16577b54adf7ee8.pdf`):**
   - Nhánh FW: `>= 2.40.0` hoặc `< 2.26.0`.
   - Giới hạn: Fixed-Point EQ (`0xA7`, `0xA8`), DRC `2-Band Butterworth bậc 1 + Full Band` (mode=2, cf_type=1), Exciter từ `1000Hz`.
   - KHÔNG gửi các khối: `0x92`, `0x98`, `0x9C`, `0xA2/0xA3`, `0xBD-C0`.
2. **Mạch NS140ver2 (`ACPWorkbench.exe` V2.39.9 — theo `ACPWorkbench-ENG.pdf`):**
   - Nhánh FW: `2.26.0` đến `2.39.x`.
   - Khai thác đủ 22 khối: Floating-Point EQ (`Param 2 = 1`), DRC `3-Band LR4 + Full Band` (mode=4, cf_type=3), Exciter từ `300Hz`, `0x92`, `0x98`, `0x9C`, `0xBD-C0`.
   - Chống xung đột: Luôn ép tắt `0x9B` (MVBass Classic) và khóa tắt `0xAF` (EQ_DRC - tránh lỗi +16dB mặc định trong `.ini` gốc).

## 5. Quy trình 5 bước & Quy tắc an toàn bắt buộc
1. **Cắm loa -> Auto-Detect -> Đọc cấu hình cũ từ chip:** Tự đồng bộ Mục 4 (Đảo kênh `DAC0 Mode 0/1`) và hiển thị bảng dữ liệu đang lưu trên chip.
2. **Bước 1 (Phân tích):** So sánh với cấu hình cũ trên chip để đề xuất bản mới tốt hơn. Khóa toàn bộ UI (`_set_ui_busy`) trong khi xử lý.
3. **Bước 2 (Xác nhận):** Người dùng kiểm tra thông số rồi bấm Xác nhận mới mở Bước 3.
4. **Bước 3 (Áp dụng thử trên RAM):** BẮT BUỘC tự sao lưu bản gốc ra `backups/*.json` trước khi ghi RAM. Nếu đọc bản gốc lỗi -> dừng nạp ngay. Chưa ghi Flash.
5. **Bước 4 (Chốt):** Lưu file `.INI` (tự sao lưu `.ini` gốc) hoặc Lưu cứng vào Flash (`0xFD`).

## 6. Lưu ý kỹ thuật khi sửa code Python
- Trong `threading` + `root.after()`, KHÔNG dùng trực tiếp biến `e` của khối `except` trong `lambda` (gây `NameError` trên Python 3); phải gán `err_msg = str(e)` và truyền qua default arg `lambda m=err_msg: ...`.
- Giao diện chia đúng 3 tab chuẩn ACPWorkbench: `Audio Module`, `Audio Effect`, `Log`.