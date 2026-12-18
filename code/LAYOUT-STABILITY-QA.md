# Kiểm thử ổn định bố cục — ANX MVSilicon AI DSP
> Ghi chú: kết quả trong tài liệu này đo trên khung preview của Figma Make, không phải thiết bị thật. Không dùng để kết luận về phần cứng.

## Dữ liệu tái hiện

| URL trong preview | Fixture |
|---|---|
| `/?fixture=extreme` | Tên mạch, firmware và thông báo lỗi dài; tên INI 80 ký tự; EQ và ngưỡng DRC tới `-9999.5 dB`; 500 sự kiện lúc mở ứng dụng. |
| `/?fixture=null` | Tên mạch, firmware, tên INI, giá trị EQ/DRC và kết quả phân tích nguồn mẫu bị thiếu; 0 sự kiện lúc mở ứng dụng. Giá trị điều khiển như trạng thái kết nối vẫn hoạt động. |
| `/` | Dữ liệu mẫu thông thường. |

## Cách đo

- Dùng `getBoundingClientRect()` để so sánh `x, y, width, height` của tiêu đề, nút chính, card và điều hướng. Ngưỡng đánh dấu sai lệch: hơn `0.5 CSS px`. Không so sánh vị trí phần tử nằm **bên trong** vùng cuộn log khi log tự cuộn.
- Chạy **48 viewport CSS khác nhau**: toàn bộ kích thước trong mục 8.1 và chiều hoán đổi của chúng, loại bỏ cặp trùng. Danh sách kích thước xem tại [bảng responsive](RESPONSIVE-QA.md).
- Chạy thêm kiểm tra tràn ngang và vùng chạm nút chính ở cỡ chữ CSS 130% trên 320×568, 390×844, 568×320 và 844×390: không phát hiện lỗi trong các phép đo này.

## Chuyển trạng thái trong cùng một màn hình

| Màn hình | Trạng thái / thao tác đã chạy | Kết quả đo | Cách giữ vị trí |
|---|---|---|---|
| Dashboard | Chưa phân tích → phân tích → xác nhận → thử RAM | Không tái hiện dịch chuyển sau khi đo lại trường hợp 1366×1024 bên dưới. | Giữ dòng tiến độ, vùng phản hồi và danh sách kết quả ở nguyên kích thước; dữ liệu thiếu hiển thị `—`. |
| USB OTG | Chưa kết nối → đang tìm → yêu cầu quyền → lỗi → thử lại → đọc chip → kết nối → ngắt | Không phát hiện dịch chuyển trong các trạng thái đã chạy. | Tiêu đề, nút chính và hai ô thao tác phụ giữ nguyên kích thước; đổi nhãn, màu và icon. |
| EQ | Chọn band, đặt về `0.0 dB`, áp dụng | Không phát hiện dịch chuyển trong các thao tác đã chạy. | Danh sách band cuộn trong vùng 9 rem, ô giá trị giữ chỗ, số dùng chữ số đồng độ rộng. Giá trị cực đoan giữ nguyên trong danh sách, còn điểm trên đồ thị được giới hạn theo trục vẽ. |
| DRC | Khôi phục mặc định → áp dụng | Không phát hiện dịch chuyển trong các thao tác đã chạy. | Ô nhập giữ kích thước và có placeholder; khi áp dụng, giá trị hiện với một chữ số thập phân và đơn vị cố định. |
| Flash | Chưa đủ bước → sẵn sàng → xác nhận → hoàn tất | Không phát hiện dịch chuyển trong các trạng thái đã chạy. | Ô xác nhận luôn chiếm cùng không gian, kể cả khi bị vô hiệu hóa. |
| Activity Log | Log dài và log rỗng; thêm sự kiện và xóa log | Không phát hiện dịch chuyển khung hoặc nút xóa; vùng log về cuối sau khi có dữ liệu mới. | Log cuộn trong vùng 12 rem; dòng mới thêm ở cuối; trạng thái rỗng giữ nguyên vùng cuộn. |
| INI | Tên dài 80 ký tự hoặc thiếu tên | Đã mở hộp thoại với cả hai fixture; ô nhập không tự nới rộng. | Một dòng nhập; dùng tên mặc định khi xuất nếu để trống. Tên dài trong phản hồi và log có thể mở để xem đầy đủ. |

Lượt đầu ghi nhận lệch **17 CSS px tại 1366×1024** trên Dashboard và menu trong một khung preview. Khi chạy lại riêng kích thước này với cả hai fixture, chờ font và bố cục ổn định trước khi lấy mốc, cả ba bước Dashboard cho sai lệch **0 CSS px**. Các phép so sánh giữa **hai tài liệu iframe riêng** cũng có chênh lệch do cách preview áp dụng CSS nền; không dùng chúng làm bằng chứng cho việc thay dữ liệu.

## Đổi cả bộ dữ liệu trong cùng viewport

Đổi URL fixture trong chính tài liệu đang đo, giữ nguyên viewport và stylesheet. So sánh 7 vùng/màn hình (Dashboard, USB, EQ, DRC, Flash, Nhật ký, hộp thoại INI) trên mỗi viewport. **48/48 viewport có sai lệch tối đa 0 CSS px** ở các phần tử đã lấy mẫu. Các lượt chưa lấy được mẫu khi chuyển màn hình ở 600×960, 960×600, 673×841, 841×673 và 768×1024 đã được chạy lại, chờ đúng màn hình và trạng thái mở hộp thoại trước khi đo.

**Tọa độ minh họa — 390×844, fixture cực đoan, đo trước/sau các chuyển đổi trong cùng màn hình:**

| Phần tử | Trước `(x, y, w, h)` | Sau `(x, y, w, h)` |
|---|---|---|
| Tiêu đề trạng thái USB | `(85, 178, 257, 22)` | `(85, 178, 257, 22)` |
| Nút chính USB | `(33, 283, 309, 56)` | `(33, 283, 309, 56)` |
| Nút chính Flash | `(33, 487, 309, 56)` | `(33, 487, 309, 56)` |
| Nút áp dụng DRC | `(33, 567, 309, 56)` | `(33, 567, 309, 56)` |
| Điều hướng dưới | `(0, 785, 390, 59)` | `(0, 785, 390, 59)` |

## Ảnh minh chứng và giới hạn

- [Ảnh ghép 390 CSS px: Dashboard, 6 trạng thái USB, EQ, DRC, Flash và log 500 dòng](figma-blob://8c8b824d6eafa88672d37323fee89844f0a1dcfa)
- [Ảnh 320×568: EQ với fixture thiếu dữ liệu](figma-blob://ab75ce759c9afcb14df414b2965d9bb2a6fbef4a)

Các ảnh là snapshot đại diện trong preview. **Chưa có bộ ảnh riêng cho từng màn hình ở từng viewport**, vì công cụ chụp preview không xuất nội dung trong các khung dùng để đo ma trận. **Chưa kiểm chứng** trên thiết bị thật với DPR, bàn phím ảo, notch và thanh địa chỉ co giãn. Bản ứng dụng chỉ mô phỏng; không đọc hoặc ghi phần cứng thật.
