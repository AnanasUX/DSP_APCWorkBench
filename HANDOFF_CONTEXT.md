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

## 7. Tiêu chuẩn Target Curve, Gain Staging & Độ động (Fletcher–Munson + 3-Band DRC)
- **Target Curve:** Sub-Bass/Bass (50–100Hz) `+2` đến `+3.5 dB`; Upper-Bass/Lower-Mid (120–350Hz) kiểm soát ù rền; Mid (500Hz–2.5kHz) mượt rõ lời; Presence (4–7kHz) cắt `-1` đến `-2.5 dB` (Q 2.5–4.0) nếu chói; Air (10–16kHz) `+1` đến `+2.5 dB`.
- **Gain Staging & Headroom:** Cắt đỉnh cộng hưởng Q hẹp (`3.0–6.0`) trước, hạn chế Boost `<= +4 dB` ở Q rộng (`0.7–1.4`), chừa Headroom `-3` đến `-6 dBFS`, Noise Gate `-68` đến `-75 dB`, Limiter `-1` đến `-3 dBFS`.
- **Chế độ đánh:** `1.0` (Mono toàn dải + HPF), `1.1` (Mono + Sub LR4 24dB/oct, tùy chọn Đảo pha/Delay), `2.0` (Stereo L/R đối xứng).
- **Nghe nhỏ (Loudness / Night Mode):** Bù Fletcher–Munson (55–100Hz & 10–14kHz) + Virtual Bass 15–25% + Exciter nhẹ; 3-Band DRC giữ ngưỡng Bass chặt hơn Mid để không kéo tụt giọng hát khi mở lớn.
- **Kiểm chứng:** So sánh `[A] <-> [B]` ở 3 mức âm lượng: Nhỏ (25%) – Vừa (60%) – Lớn (85–90%) trước khi Lưu Flash (`0xFD`).

## 8. Quy tắc Lean DSP Allocation (Tối ưu MIPS/RAM & Phân tần)
- **`Out-EQ 0xA8` (Phân tần):** Chế độ `1.1` nạp đúng 3 băng LR4 (Sub HPF + Sub LPF 120–220Hz + Mid/Treble HPF), tắt các băng thừa. Chế độ `1.0` / `2.0` đặt 1 băng HPF bảo vệ củ loa.
- **`Pre-EQ 0xA7` (Ngân sách 3–5 băng):** Không đặt trùng HPF với `Out-EQ`; chỉ bật tối đa 3–5 băng (cắt ù thùng, lực Bass, rõ Mid, dịu chói/sáng Treble); `f5`–`f9` tắt (`—`).
- **Chống trùng lặp hiệu ứng:** Mặc định tắt `MV3D`, `MV3D Plus`, `Stereo Widener`, `Low Level Comp`; giữ `MVBass <= 20%` và `Exciter <= 15%` nếu đã cộng trên `Pre-EQ`; luôn giữ `3-Band DRC + Limiter` và `Noise Gate`.

## 9. Hardware-Aware AI Crossover Optimization
- **Phân tích phần cứng trước, tối ưu phân tần sau:** Đọc hồ sơ củ loa (Model, RMS/Peak, trở kháng, độ nhạy, Fs, đáp tuyến), phân kênh DAC0, và toàn bộ cấu hình DSP hiện hành từ chip (HPF, LPF, Crossover, Filter Type, Slope, Gain, Effect state) trước khi tính Crossover.
- **Xử lý dữ liệu thiếu:** Không tự bịa thông số; phân biệt dữ liệu đọc từ chip / người dùng khai báo / đo thực tế; đánh dấu `UNKNOWN` nếu thiếu và không tự áp dụng phân tần chưa xác minh.
- **Thực thi an toàn:** Giữ bản gốc `[A]` để phục hồi, hiển thị Before / After, chỉ nạp RAM sau khi người dùng xác nhận, không tự bật Effect đang tắt, không tự lưu Flash (`0xFD`).

## 10. AI Acoustic Intent-to-DSP Parameter Engine
- **Chuyển đổi ý định -> tham số số học:** Không trả lời cảm tính; mọi đề xuất phải là giá trị số hợp lệ (`F0`, `Gain`, `Q`, `Filter Type`, `HPF/LPF`, `Crossover`, `Slope`, `Threshold`, `Ratio`, `Attack`, `Release`, `Cutoff`, `Intensity`) ánh xạ được sang register thực tế.
- **Gắn nguồn gốc dữ liệu:** Phân biệt `Hardware Read`, `User Profile`, `Measurement`, `AI Calculated`, `AI Recommended`, `Unknown` (đánh dấu `NEEDS_DATA` nếu thiếu, không tự bịa).
- **Quy trình thực thi:** `AI Proposal -> Validator -> DSP Mapper -> User Confirm -> RAM Write -> Read-back Verification` (không tự lưu Flash `0xFD`).

## 7. Thông số phần cứng thực tế & Giao thức USB HID bổ sung
- **Loa tham chiếu hiện tại (`Nature Sounds` — Mạch NS140ver2):**
  - USB HID: `VID = 0x8888`, `PID = 0x1719`, `Interface = 4`, `Usage Page = 0xFF00`, `Usage = 0x55AA`, `product_string = "Nature Sounds"`.
  - Firmware: `fw_type = 0x30 (48)`, `BPxx Audio Play SDK v0.3.2`, `Effect Lib v3.3.2` — phản hồi đủ `23/23` khối lệnh của hồ sơ **NS140ver2**.
- **Nhận diện SDK `v0.x` (`detect_profile_by_firmware` & `detectProfileFromFw`):**
  - Nếu `fw_ver < 1.0.0` và `lib_ver >= 3.3.0` (vd: `FW v0.3.2 | Lib v3.3.2`) → tự nhận diện là **NS140ver2**.
- **Cơ chế truyền/nhận USB HID (256/257 byte & `GET_REPORT`):**
  - Kích thước Report là `256` byte (`257` byte trên Windows `hidapi` gồm `1` byte Report ID `0x00`).
  - Mạch `BPxx Audio Play SDK v0.3.2` không đẩy phản hồi qua Interrupt IN (`dev.read()` / `bulkTransfer` IN) mà trả qua **Control Transfer `GET_REPORT`**:
    - Python (`hidapi`): fallback sang `dev.get_input_report(0, 257)` (và ghi nhớ cờ `_hid_use_get_report = True` để đọc 12–23 khối chỉ trong ~`0.4–0.8s`).
    - Android (`UsbDeviceConnection`): fallback sang `controlTransfer(0xA1, 0x01, 0x0100, intf.id, rx, reportSize, timeout)` (và `SET_REPORT` `0x21, 0x09, 0x0200` nếu không có endpoint OUT).
  - Bắt buộc đóng hoàn toàn `ACPWorkbench.exe` (kể cả tiến trình chạy ngầm trong khay hệ thống) trước khi kết nối để tránh xung đột đọc HID IN.

## 8. Chức năng mới trên `tool_eq_dsp.py` & Bản Android OTG (`android_dsp_otg/`)
- **Đồng bộ `pywebview` (`ApiBridge`) thời gian thực:**
  - `MVSiliconAITunerApp.ui_bridge` tự đẩy `onBackendState(...)`, `renderDspTables(...)`, `appendLog(...)` mỗi khi dò thiết bị, đọc chip, phân tích AI hoặc đổi trạng thái bận.
  - Sửa mapping `pre_eq_bands` / `out_eq_bands` (`enable` → `en`, `gain_db` → `gain`) trong `_push_tables_js`.
- **Lưu & xuất file `.INI` / Flash:**
  - **Bước 4B: Lưu Flash (`0xFD`):** mở khóa sau khi kết nối + xác nhận + nạp thử RAM (`has_tested_on_ram`), ghi cứng cấu hình đang thử vào Flash của chip.
  - **Lưu `.INI` bản AI đã chỉnh (`btn-export-ai` / `_export_ai_ini`):** lưu bản sao cấu hình AI gần nhất vào `self.last_ai_dsp`, cho phép xuất lại file `.INI` bản AI bất cứ lúc nào kể cả khi đã chuyển nghe thử A/B. Đã sửa `_export_ini_from_dsp` để xuất đúng từng nguồn (`ChipGoc` vs `AI_Edited`).
- **Ứng dụng Android OTG (`android_dsp_otg/`):**
  - `OtgMvsiliconManager.kt` hỗ trợ cả **USB Serial** (`UsbSerialProber`) và **USB HID** (`VID 0x8888`, `0x10D6`, `0x0483`) kèm `GET_REPORT` / `SET_REPORT`.
  - File APK build sẵn (Gradle 8.11.1, `compileSdk/targetSdk 34`): `android_dsp_otg/app-debug.apk` và `android_dsp_otg/app/build/outputs/apk/debug/app-debug.apk`.