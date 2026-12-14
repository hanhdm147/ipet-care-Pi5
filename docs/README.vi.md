# iPET CARE — Hệ thống Camera AIoT + Mobile Web App (Raspberry Pi 5)

Bản tích hợp đầy đủ giữa **Raspberry Pi 5 + Camera Module 3** và **giao diện UX/UI mobile-first iPET CARE App** (5 tab: Today, Pets, Live, Forum, Alerts + trang Account).

## Điểm mới đã kết nối với giao diện App của bạn
- **Tab Today:** Tự động hiển thị Wellbeing Status Card (Xanh OK / Cam chú ý / Đỏ khẩn cấp), tổng số lượt đi vệ sinh hôm nay, số lượt vào vùng nguy hiểm, clip Vlog mới nhất và lịch nhắc chăm sóc từ SQLite thật trên Pi.
- **Tab Pets (Pet Passport):** Hỗ trợ đầy đủ hồ sơ thú cưng, Health Records, Reminders, đồng thời **upload nhiều ảnh mèo thật** lên `/api/pets` và `/api/pets/{id}/photos` để Pi 5 học nhận diện từng con mèo (Multi-Cat Re-ID).
- **Tab Live:** Hiển thị luồng camera trực tiếp từ Pi 5 (`/video_feed`), tích hợp **chạm vẽ đa giác (Polygon)** ngay trên khung hình để tạo Vùng nguy hiểm (`danger`) & Khu vực vệ sinh (`litter`), xem và tải các **clip Vlog 10–15s chuẩn MP4 H.264** do Gemini Flash phân loại.
- **Tab Alerts & Báo thức:** Kết nối WebSocket thời gian thực (`/ws`) bật màn hình đỏ nhấp nháy + còi hú Web Audio + rung điện thoại (`Vibration API`) khi mèo vào vùng cấm ≥ 3 lần/8h (Demo: 2 phút) hoặc ở yên > 5 phút (Demo: 10 giây).
- **Tab Forum & Account:** Lưu trực tiếp vào SQLite cục bộ trên Pi (không cần đăng nhập Claude), cho phép chia sẻ thẳng clip Vlog 10–15s lên Forum và xem trạng thái FPS/Camera/Demo Mode của Pi 5.

## Chạy nhanh trên Raspberry Pi 5
```bash
unzip ipet_care_pi5_linked.zip
cd ipet_care
chmod +x scripts/setup_pi5.sh
./scripts/setup_pi5.sh
nano .env   # điền GEMINI_API_KEY, chọn VIDEO_SOURCE=picamera hoặc video
source venv/bin/activate
python main.py
```
Sau đó mở trên điện thoại hoặc laptop chung Wi-Fi tại `http://<IP_PI>:8000`.
