# Đánh giá UI và backend — ANX MVSilicon AI DSP

## 1. Kiến trúc thực tế

- `tool_eq_dsp.py` là ứng dụng chính. Tkinter giữ trạng thái và logic phần cứng (HID/UART, giao thức MVSilicon, phân tích, AI, lưu INI/Flash). pywebview hiển thị giao diện.
- Giao diện được nạp từ `code/dist/index.html` nếu file tồn tại, ngược lại dùng `HTML_UI` nhúng trong `tool_eq_dsp.py`.
- Hai phía nói chuyện qua `ApiBridge`: JS gọi `window.pywebview.api.<tên_hàm>()`, Python đẩy trạng thái bằng `evaluate_js` vào `onBackendState`, `appendLog`, `renderDspTables`.
- `android_dsp_otg/` là ứng dụng Android riêng (Kotlin), không dùng chung code với bản Windows.
- `ACPWorkbench.exe`, `ACPWorkbench_V2.44.2.exe` là phần mềm gốc của hãng, dùng để đối chiếu, không được sửa.

## 2. Lỗi đã phát hiện và đã sửa

| # | Vị trí | Lỗi | Hậu quả | Đã sửa |
|---|---|---|---|---|
| 1 | `code/vite.config.ts` | `base: '/'` | Đường dẫn tài nguyên tuyệt đối, khi pywebview mở bằng file:// thì trang trắng | Đổi thành `./` |
| 2 | `code/dist/index.html` | `<script type="module" crossorigin>` | Trình duyệt/WebView chặn module từ file://, trang trắng (đã kiểm chứng bằng Chromium) | Thêm `scripts/file-friendly.mjs` chạy sau build, đổi sang `defer` |
| 3 | `code/src/App.tsx` (bản trước) | Không gọi `pywebview.api`, không định nghĩa `onBackendState`/`appendLog`/`renderDspTables` | Backend đẩy trạng thái vào hàm không tồn tại, UI không bao giờ điều khiển được phần cứng | Thêm `code/src/bridge.ts`, nối trạng thái, log, các nút Dò thiết bị, Phân tích, Xác nhận, Thử RAM, Lưu INI, Lưu Flash |
| 4 | `tool_eq_dsp.py` | Mọi hàm `ApiBridge` chạy trên luồng pywebview nhưng chạm vào widget Tkinter | Tkinter không an toàn đa luồng, có thể treo hoặc crash | Mọi hàm public được chuyển sang luồng Tk qua hàng đợi (`_call_tk`, `attach`, `_pump`) |
| 5 | `tool_eq_dsp.py` | `_switch_ab_ram` khai báo 4 lần, giống hệt nhau | Dễ sửa nhầm bản không được dùng | Xóa 3 bản trùng, giữ lại bản cuối (đúng bản Python đang dùng) |
| 6 | `code/index.html`, UI | Tiêu đề và mô tả còn chữ cũ | Không nhất quán thương hiệu | Đã đổi "ANX MVSilicon AI DSP" |

## 3. Chưa nối với backend (vẫn là dữ liệu mô phỏng khi chạy trong pywebview)

- **EQ và đáp tuyến tần số**: biểu đồ và danh sách dải vẫn dùng mảng `exampleEq`. Cần ánh xạ từ `tables.pre_eq` / `tables.out_eq` (đã được backend đẩy về qua `renderDspTables`, nhưng React chưa lưu lại).
- **DRC**: chưa có hàm backend nhận tham số DRC từ giao diện. Nút "Áp dụng DRC" vẫn chỉ cập nhật phiên mô phỏng.
- **Ngắt kết nối**: backend không có hàm ngắt. Nút được khóa và ghi chú rõ.
- **Sao lưu, khôi phục, chuyển A/B**: có hàm trong `bridge.ts` nhưng chưa có nút trong giao diện.
- **Nhật ký**: khi chạy thật, nhật ký chỉ hiển thị log của backend. Nút "Xóa log" bị khóa vì backend không có hàm xóa.
- **Thông tin đầu vào phân tích** (kích thước thùng, loa, mục tiêu âm thanh, API key): giao diện chưa có ô nhập. Hiện truyền payload rỗng, backend dùng giá trị mặc định.
- **Font**: giao diện tải Be Vietnam Pro từ Google Fonts. Khi không có mạng, sẽ dùng font hệ thống.

## 4. Rủi ro cần kiểm tra trên máy Windows

- `run_step_by_step` tạo thread riêng và gọi `root.after` từ thread đó. Đây vẫn là lỗi đa luồng cũ, chưa sửa trong phạm vi này. Cần sửa tiếp bằng cách đẩy mọi cập nhật Tk qua hàng đợi.
- `messagebox` được gọi trong luồng Tk qua bridge. Hộp thoại sẽ chặn cho tới khi người dùng đóng, lúc đó bridge cũng chờ theo.
- `HANDOFF_CONTEXT.md` còn mô tả "Python Tkinter GUI", không đúng với kiến trúc pywebview hiện tại. README và HANDOFF nên được cập nhật.
- `code/node_modules` trong bản nén là của Windows (binary `.node`). Không dùng để build trên Linux. Trên Windows chạy `pnpm install` lại.

## 5. Cách kiểm thử trên Windows

1. `cd code && pnpm install && pnpm build` (build đã tự chạy bước file-friendly).
2. `python tool_eq_dsp.py` (cần `pip install pywebview requests pyserial hidapi`).
3. Kiểm tra cửa sổ có hiện giao diện mới, không trắng.
4. Kiểm tra banner mô phỏng không xuất hiện khi chạy trong pywebview.
5. Cắm loa NS140ver2, đóng `ACPWorkbench.exe` trước khi dò thiết bị, bấm "Bắt đầu kết nối", kiểm tra chip đổi thành "Đã kết nối" và nhật ký có dòng mới.
6. Chạy "Bước 1" và "Bước 2", kiểm tra log cập nhật đúng từng bước.
7. Chỉ thử "Lưu Flash" trên loa phụ, không thử trên loa đang dùng.

## 6. Khi gặp lỗi trên Windows

Chạy `python check_env.py` (hoặc double-click `run_app.bat`) và gửi toàn bộ output, kèm ảnh chụp màn hình nếu có. Script kiểm tra Python, các thư viện, file `code\dist\index.html`, `ACPWorkbench.exe` và thiết bị HID đang cắm.

Khi `code\dist\index.html` không tồn tại, `tool_eq_dsp.py` in cảnh báo và dùng giao diện dự phòng cũ trong Python.
