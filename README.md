# QUIZ MASTER

Ứng dụng web tạo đề từ PDF/Word/ảnh, cắt vùng ảnh câu hỏi, thiết lập đáp án, xuất bản link cho học sinh và chấm điểm tự động.

## Chạy thử trên máy

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
# đặt mật khẩu quản trị (mặc định chỉ để chạy thử là 1806)
# Windows PowerShell: $env:ADMIN_PASSWORD="matkhau-rieng"
# macOS/Linux: export ADMIN_PASSWORD="matkhau-rieng"
uvicorn main:app --reload
```
Mở `http://127.0.0.1:8000`. Đường dẫn `/exam/{mã-đề}` là trang học sinh.

## Đưa lên Render

1. Đẩy toàn bộ thư mục này lên một GitHub repository.
2. Trên Render chọn **New + → Blueprint**, kết nối repository và dùng `render.yaml`.
3. Nhập `ADMIN_PASSWORD` riêng tại phần Environment; không dùng mật khẩu mặc định 1806.
4. Đợi deploy, mở URL Render. Dùng mật khẩu quản trị để tạo đề.

## Lưu ý triển khai

- PostgreSQL lưu đề và bài nộp. Tệp gốc tải lên nằm trong thư mục `uploads`; để giữ tệp gốc lâu dài trên Render cần gắn Persistent Disk vào `/opt/render/project/src/uploads` hoặc dùng object storage. Ảnh câu hỏi đã cắt được lưu cùng dữ liệu đề trong PostgreSQL.
- PDF được hiển thị bằng PDF.js từ CDN trong trình duyệt. Word có thể tải lên để lưu nguồn, nhưng hiện tại thao tác chọn vùng trực quan hỗ trợ PDF và ảnh; với Word nên xuất PDF trước khi tải lên.
- Đây là bản MVP chạy được, chưa có tài khoản giáo viên nhiều cấp, chống gian lận nâng cao, giới hạn một lần nộp theo từng học sinh, hoặc sao lưu tự động.
