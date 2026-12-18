# TỔNG HỢP CÁC HÃNG LOA LỚN HIỆN NAY & ỨNG DỤNG CHO DSP MVSILICON

Tài liệu này tổng hợp **12 hãng loa lớn**, phân theo **3 nhóm sản phẩm** để tham chiếu cấu trúc củ loa, dải tần công bố và cách xử lý DSP khi căn chỉnh hệ loa **1.1 / 3 đường tiếng** trên mạch MVSilicon (`NS140ver2` / `T1plus`).

*(Lưu ý: Dải tần hãng công bố tùy model sử dụng chuẩn đo `-6 dB`, `±3 dB` hoặc thông số tổng thể của cả thùng gốc.)*

---

## 1. Nhóm di động & tiệc (Ưu tiên lực trầm, SPL lớn & kiểm soát méo)

| Hãng & model tiêu biểu | Cấu trúc củ loa & công suất | Dải tần công bố | Điểm đặc trưng về âm thanh & DSP |
| :--- | :--- | :--- | :--- |
| **JBL** (Boombox 4 / Xtreme 4 / Charge 6) | **Boombox 4:** `2 × 5" (123 mm)` woofer, `2 × 0.75" (20 mm)` tweeter, `2` PR tròn + `1` PR racetrack (`2 × 65 W` + `2 × 40 W` AC). **Xtreme 4:** `2 × 2.75"` + `2 × 0.75"`. **Charge 6:** `53 × 93 mm` + `20 mm` (`45 W`) | `37 Hz – 20 kHz` (Boombox 4); `44 Hz – 20 kHz` (Xtreme 4); `56 Hz – 20 kHz` (Charge 6) | Bass lực mạnh, rõ nhịp; kết hợp màng cộng hưởng thụ động và giới hạn động để mở lớn vẫn sạch tiếng |
| **Sony** (ULT Field 7) | **2-way:** `2 × 4.49"` woofer + `2 × 1.81"` tweeter | Dòng thiên siêu trầm, thông số hãng theo dạng lý thuyết toàn dải (`20 Hz – 20 kHz`) | Dùng **Sound Field Optimization** (micro đo môi trường) để tự chỉnh cân bằng âm theo không gian |
| **Bose** (SoundLink Max) | `2 × 89 mm` full-range + `1 × 23 mm` tweeter + `2` PR racetrack (`104 × 79 mm`) | Không công bố con số cứng, thiên trầm lực và vocal rõ | Công nghệ **Articulated Array** mở trường âm; nén động giữ tiếng đầy đặn ngay cả khi nghe nhỏ |
| **Anker Soundcore** (Boom 2 Plus) | `2 × 50 W` woofer + `2 × 20 W` tweeter (`100 W` chuẩn / `140 W` khi bật BassUp 2.0) | Xuống tới `40 Hz` | Tăng cường trầm chủ động bằng **BassUp 2.0**, tùy chỉnh EQ qua app để dùng ngoài trời |

---

## 2. Nhóm tại gia, thiết kế & đa hướng (Mẫu chuẩn về phối ghép `2.1` / `3-way`)

| Hãng & model tiêu biểu | Cấu trúc củ loa & công suất | Dải tần công bố | Điểm đặc trưng về âm thanh & DSP |
| :--- | :--- | :--- | :--- |
| **Harman Kardon** (Go + Play 3 / Onyx Studio 9) | **Go + Play 3 (2.1):** `1 × 5" (130 mm)` sub + `2 × 2.75" (70 mm)` mid + `2 × 20 mm` tweeter (`160 W RMS`). **Onyx 9 (3-way):** `1 × 120 mm` woofer + `3 × 20 mm` tweeter (`50 W RMS`) | `43 Hz – 20 kHz (-6 dB)` (Go + Play 3); `50 Hz – 20 kHz (-6 dB)` (Onyx 9) | Tự động hiệu chỉnh âm phòng (*auto-calibration / Self-Tuning*); cân bằng mượt, bass ấm không đục lời |
| **Marshall** (Woburn III) | **3-way:** `1 × 6"` woofer (`90 W`) + `2 × 2"` mid (`30 W`) + `2 × 0.75"` tweeter (`30 W`), tổng `150 W` | `35 Hz – 20 kHz` | Tách hẳn 3 đường tiếng; tích hợp **Dynamic Loudness** và **Placement Compensation** bù theo vị trí đặt |
| **Bang & Olufsen** (Beosound A5 / Beolit 20) | **A5:** `1 × 5.25"` woofer + `2 × 2"` full-range + `1 × 0.8"` tweeter (`4 × 70 W` = `280 W`). **Beolit 20:** `1 × 5.5"` woofer + `3 × 1.5"` full-range + `2 × 4"` PR | `32 Hz – 23 kHz`, `101 dB SPL` (A5); `37 Hz – 20 kHz`, `93 dB SPL` (Beolit 20) | Mỗi củ loa có kênh Class D riêng (A5), âm trường rộng và sạch dải trung-trầm |
| **Klipsch** (The Three Plus) | **2.1:** `1 × 5.25" (133 mm)` woofer + `2 × 2.25" (57 mm)` full-range + `2 × 5.25"` PR (`120 W RMS`) | `45 Hz – 20 kHz` | Giữ chất trung âm mộc và treble tơi rõ; thùng có màng cộng hưởng đối xứng |
| **JBL dòng Home** (Authentics 500) | **3.1 / 3-way:** `1 × 6.5" (165 mm)` woofer + `3 × 2.75" (70 mm)` mid + `3 × 1" (25 mm)` tweeter vòm nhôm (`270 W`) | `40 Hz – 20 kHz (-6 dB)` | Cho thấy cách JBL làm 3 đường tiếng tại gia khác hẳn dòng di động 2 đường tiếng |
| **Sonos** (Era 300) | **2-way thùng kín:** `2` woofer + `4` tweeter góc nghiêng (`6` mạch Class D) | Không công bố mốc dB cố định | Tối ưu âm thanh không gian Dolby Atmos và tự chỉnh EQ theo phòng bằng **Trueplay** |

---

## 3. Nhóm Hi-Fi Active & Hi-End (Cắt chủ động chuẩn xác & thùng kiểm soát cực chặt)

| Hãng & model tiêu biểu | Cấu trúc củ loa & công suất | Dải tần công bố | Điểm đặc trưng về âm thanh & DSP |
| :--- | :--- | :--- | :--- |
| **Bowers & Wilkins** (Zeppelin Pro Edition) | **2.1 / 3-way:** `1 × 6" (150 mm)` sub + `2 × 3.5" (90 mm)` mid FST + `2 × 1" (25 mm)` tweeter vòm titan (`240 W`) | `35 Hz – 24 kHz` | Dải cao mở rộng rõ nét, trung âm tách lớp khỏi sub nhờ củ mid FST riêng |
| **Devialet** (Phantom Ultimate 98 dB / Phantom I 103 dB) | **Ultimate 98 dB:** `2-way` thùng kín (`2` woofer đánh ngang + `1` full-range vòm nhôm, `400 W RMS`). **Phantom I 103 dB:** `3-way` (`500 W RMS`) | `18 Hz – 25 kHz` (Ultimate 98 dB) | Xử lý DSP bảo vệ hành trình màng ở áp suất rất cao, ép thùng kín xuống siêu trầm sâu |
| **KEF** (LSX II LT) | **Củ đồng trục Uni-Q:** `115 mm` LF/MF + `19 mm` tweeter vòm nhôm (`70 W` LF + `30 W` HF mỗi loa) | `54 Hz – 28 kHz (±3 dB)`, `102 dB SPL` | Điểm phát âm đồng tâm giúp mượt pha tại vùng giao mid/treble; khi ghép sub ngoài chỉ cần đặt LPF/HPF trùng tần số |
| **Edifier** (S3000MKII) | **Active 2.0:** `6.5"` mid-bass nhôm + tweeter màng phẳng planar magnetic (`256 W RMS`) | Chuẩn Hi-Res, giải mã `24-bit/192 kHz` | Bi-amp riêng từng dải trên chip XMOS/TI, kiểm soát dải động tách bạch, rất ít méo khi nghe gần |

---

## 4. Bài học thực tế cho cấu hình DIY `1.1` trên `MVSilicon`

* **Sát nhất với cấu hình của bạn (`Bombbox 4` + `Pioneer 6Ω` + `Treble Dome 4Ω`, thùng `12.6 L` thông hơi):**
  * Nên lấy **Harman Kardon Go + Play 3**, **Marshall Woburn III** và **B&W Zeppelin Pro Edition** làm hình mẫu — cả ba đều tách riêng `1` củ sub `5–6"` gánh dải đáy để giải phóng củ `Mid` (`2–3.5"`) chuyên giọng hát và `Treble` (`0.75–1"`) làm chi tiết.
* **Cẩn thận khi mượn thông số từ loa thương mại:**
  * Cùng củ bass `Boombox 4`, loa hãng chạy cặp `2 × 5"` kèm màng cộng hưởng thụ động trong thể tích riêng, còn thùng DIY của bạn là **thùng thông hơi** `1` củ. Vì vậy **không chép nguyên mốc `37 Hz` của hãng** mà vẫn phải đặt `HPF` trên `Out-EQ 0xA8` bám sát cộng hưởng ống hơi thực tế (`~50–55 Hz LR4`) để bảo vệ hành trình màng.
* **Mẹo mô phỏng "chất hãng" gọn nhẹ trên `NS140ver2` / `T1plus`:**
  * **Kiểu JBL / Sony** (bass căng, mở lớn không phè): Nhấn gọn vùng lực trên `Pre-EQ` (tối đa `3–5` băng hoạt động) + nén `Low Band DRC` chặt hơn `Mid` + `Full Limiter` an toàn.
  * **Kiểu Harman Kardon / B&O** (mượt, rõ lời, ít mệt tai): Giữ `Mid` sạch khỏi bass đục bằng `LR4`, giảm nhẹ vùng dễ gắt `3.5–5 kHz` và mở nhẹ độ thoáng trên `10 kHz`.
  * **Kiểu Marshall / Bose** (nghe nhỏ vẫn đầy đặn): Thay vì kéo EQ dải trầm quá cao, chỉ bật nhẹ `MVBass` (`≤ 15–20%`) hoặc `Exciter` nhẹ và giữ tắt các khối phụ (`MV3D`, `Widener`, `Low Level Comp`, `Phase Control`) để không đầy bộ nhớ chip.