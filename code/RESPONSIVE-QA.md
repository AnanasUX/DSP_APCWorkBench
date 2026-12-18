# Kết quả kiểm thử responsive — ANX MVSilicon AI DSP
> Ghi chú: kết quả trong tài liệu này đo trên khung preview của Figma Make, không phải thiết bị thật. Không dùng để kết luận về phần cứng.

Kiểm tra trên trình duyệt Make bằng khung có **viewport CSS thực**, không phải thiết bị vật lý. Với mỗi cặp kích thước, chạy ở cỡ chữ gốc **100% và 130%**. Kích thước trùng chỉ chạy một lần. Phép đo tự động kiểm tra tràn ngang toàn trang, cắt ngang phần tử văn bản và vùng chạm 44×44 CSS px của nút hiển thị. Các nút được kích hoạt để đi qua cả sáu trạng thái USB và để tạo nhật ký dài. “Đạt” bên dưới chỉ áp dụng cho những phép kiểm tra này, không thay thế kiểm thử trực quan hay kiểm thử phần cứng.

**A** = Dashboard · **U** = USB OTG (chưa kết nối, đang tìm, yêu cầu quyền, đang đọc chip, đã kết nối, lỗi) · **E** = EQ · **D** = DRC · **F** = Lưu Flash · **L** = Nhật ký dài · **I** = hộp thoại lưu INI.

| Kích thước mục tiêu | Kích thước hoán đổi chiều | Màn hình | Kết quả cả hai chiều | Lỗi đo được |
|---|---|---|---|---|
| 320×568 | 568×320 | A U E D F L I | Đạt | — |
| 360×640 | 640×360 | A U E D F L I | Đạt | — |
| 360×780 | 780×360 | A U E D F L I | Đạt | — |
| 375×667 | 667×375 | A U E D F L I | Đạt | — |
| 375×812 | 812×375 | A U E D F L I | Đạt | — |
| 390×844 | 844×390 | A U E D F L I | Đạt | — |
| 393×852 | 852×393 | A U E D F L I | Đạt | — |
| 402×874 | 874×402 | A U E D F L I | Đạt | — |
| 430×932 | 932×430 | A U E D F L I | Đạt | — |
| 360×800 | 800×360 | A U E D F L I | Đạt | — |
| 384×854 | 854×384 | A U E D F L I | Đạt | — |
| 412×915 | 915×412 | A U E D F L I | Đạt | — |
| 412×892 | 892×412 | A U E D F L I | Đạt | — |
| 428×926 | 926×428 | A U E D F L I | Đạt | — |
| 432×960 | 960×432 | A U E D F L I | Đạt | — |
| 600×960 | 960×600 | A U E D F L I | Đạt | — |
| 673×841 | 841×673 | A U E D F L I | Đạt | — |
| 768×1024 | 1024×768 | A U E D F L I | Đạt | — |
| 820×1180 | 1180×820 | A U E D F L I | Đạt | — |
| 834×1194 | 1194×834 | A U E D F L I | Đạt | — |
| 1024×768 | 768×1024 | A U E D F L I | Đạt | — |
| 1024×1366 | 1366×1024 | A U E D F L I | Đạt | — |
| 1366×768 | 768×1366 | A U E D F L I | Đạt | — |
| 1440×900 | 900×1440 | A U E D F L I | Đạt | — |
| 1920×1080 | 1080×1920 | A U E D F L I | Đạt | — |

**Tổng: 48/48 cặp chiều rộng × chiều cao không trùng đã chạy và đạt các phép đo trên.** Đã kiểm tra luồng xác nhận Flash mô phỏng, tạo tải xuống INI, áp dụng EQ/DRC, xóa nhật ký và đổi giao diện sáng/tối trong preview.

## Ảnh minh chứng

- [Dashboard — bố cục 375×667, giao diện sáng](figma-blob://4456be6147dba7a8a0074f3075c140b5fe618095)
- [Bộ ảnh cắt đại diện ở chiều rộng 375 CSS px — sáu trạng thái USB, EQ, DRC, Lưu Flash và nhật ký 36 sự kiện](figma-blob://6238d7f304fdcc4ed8c90c8e37b6e2c471741a89)

Đây là ảnh snapshot của preview, **không** phải bộ ảnh toàn màn hình cho từng kích thước/hướng. Công cụ chụp preview không xuất được nội dung bên trong các khung dùng để đo ma trận. Các kích thước khác đã chạy phép đo nhưng **chưa có ảnh minh chứng riêng**.

## Chưa xác minh

- DPR thực của từng mẫu điện thoại, notch/Dynamic Island và thanh gesture trên OS thật.
- Bàn phím ảo và thanh địa chỉ động trên Safari iOS/Chrome Android, bao gồm việc nút xác nhận vẫn nằm trong vùng nhìn thấy khi nhập EQ, DRC và tên INI.
- Dynamic Type/cỡ chữ cấp hệ điều hành, chế độ đọc và chế độ tiết kiệm pin. Cỡ chữ gốc CSS 130% không thay thế các chế độ này.
- Đối chiếu trực quan mọi màn hình ở từng kích thước, gồm kiểm tra chồng lấn theo chiều dọc.
- USB OTG, đọc chip, RAM và ghi Flash thật. Bản web chỉ mô phỏng; dữ liệu phiên không được lưu trên máy chủ.
