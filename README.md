# Đồng bộ hồ sơ sinh viên từ Academic sang LMS

Hai ứng dụng Flask chạy độc lập trên cùng máy. Academic lưu hồ sơ gốc trong `data/academic.db`. LMS lưu bản sao trong `data/lms.db`. Cả hai tự tạo cơ sở dữ liệu và nạp 10 sinh viên giả lập (`SV001` đến `SV010`) trong lần chạy đầu tiên.

## Cài đặt và chạy trên macOS

Mở terminal tại thư mục dự án. Tạo môi trường Python và cài thư viện ở lần thiết lập đầu tiên.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Tạo chứng chỉ HTTPS dành cho localhost một lần. Máy cần có lệnh `openssl`.

```bash
.venv/bin/python -m local_tls
```

Ở terminal 1, chạy LMS.

```bash
.venv/bin/python -m flask --app lms.app run --port 8001 --cert certs/localhost.pem --key certs/localhost-key.pem
```

Ở terminal 2, chạy Academic.

```bash
.venv/bin/python -m flask --app academic.app run --port 8000 --cert certs/localhost.pem --key certs/localhost-key.pem
```

Mở [danh sách Academic](https://127.0.0.1:8000/), [danh sách LMS](https://127.0.0.1:8001/) và [nhật ký đồng bộ](https://127.0.0.1:8000/logs) trên trình duyệt. Dừng từng ứng dụng bằng `Ctrl+C` ở terminal tương ứng.

Academic xác minh tên máy chủ và chứng chỉ HTTPS của LMS. Nếu chạy LMS bằng chứng chỉ khác, đặt `LMS_CA_FILE` thành đường dẫn chứng chỉ tin cậy trước khi chạy Academic. Thư mục `certs/` chứa chứng chỉ và khóa riêng của từng máy, được Git bỏ qua.

Có thể kiểm tra API bằng chứng chỉ đã tạo mà không cần cài chứng chỉ vào macOS.

```bash
curl --cacert certs/localhost.pem https://127.0.0.1:8001/api/students
```

Nếu Safari hoặc Chrome hỏi về độ tin cậy, có thể nhập riêng `certs/localhost.pem` vào **Keychain Access** và tin cậy chứng chỉ này cho SSL trên máy phát triển.

## Kịch bản demo

Chạy các ca sau trên dữ liệu mẫu và dùng **Đồng bộ tất cả sang LMS** để đối chiếu số liệu trong nhật ký.

| Ca thử | Thao tác | Kết quả cần thấy |
|---|---|---|
| Đồng bộ thành công | Sửa email `SV003` trên Academic thành `sv003.moi@example.com`. Mở LMS để xem email cũ, bấm **Đồng bộ tất cả sang LMS** trên Academic rồi tải lại trang LMS. | LMS đổi từ `sv003@example.com` sang `sv003.moi@example.com`. Nhật ký ghi 1 cập nhật và 9 không đổi. |
| LMS không sẵn sàng | Sửa email `SV004` trên Academic thành `sv004.moi@example.com`, dừng LMS rồi bấm đồng bộ. | Nhật ký ghi 10 lỗi kết nối. Bật lại LMS, kiểm tra email cũ của `SV004` rồi đồng bộ lại. Nhật ký ghi 1 cập nhật và 9 không đổi. |
| Email sai định dạng | Chạy lệnh nạp dữ liệu lỗi bên dưới, tải lại trang Academic rồi bấm đồng bộ. | LMS giữ `sv005@example.com`. Nhật ký ghi HTTP `422` cho `SV005` và 9 hồ sơ không đổi. |
| Chạy lại | Sửa email `SV005` về `sv005@example.com` trên Academic. Bấm đồng bộ lần nữa. | LMS vẫn có 10 hồ sơ và nhật ký ghi 10 hồ sơ không đổi. |

Để nạp email sai cho `SV005`, mở thêm terminal ở thư mục dự án và chạy lệnh sau. Lệnh cập nhật hồ sơ mẫu trong Academic để kiểm thử chính bước kiểm tra đầu vào của LMS.

```bash
.venv/bin/python -m flask --app academic.app demo-invalid-email
```

## So sánh dữ liệu trước và sau đồng bộ

Trên Academic, chọn [So sánh dữ liệu](https://127.0.0.1:8000/compare). Academic gọi `GET /api/students` của LMS rồi đối chiếu họ tên và email theo `student_id`.

1. Sửa email của `SV003` trong Academic rồi mở lại trang so sánh. Dòng `SV003` ghi **Khác dữ liệu** và hiển thị cả hai email.
2. Bấm **Đồng bộ** ngay tại dòng `SV003`. Nhật ký của lần chạy chỉ có một dòng cho `SV003`. Chọn **So sánh dữ liệu** để kiểm tra trạng thái **Trùng khớp**.
3. Thêm một sinh viên mới ở Academic để quan sát trạng thái **Chưa có bên LMS** trước đồng bộ. Nếu dừng LMS rồi mở lại trang so sánh, Academic sẽ báo lỗi kết nối.

## Đồng bộ một sinh viên khi LMS dừng

Sửa email của `SV004` trong Academic, dừng LMS rồi bấm **Đồng bộ** ở dòng `SV004` trên trang **Sinh viên**. Nhật ký hiển thị một lỗi kết nối cho `SV004`. Bật lại LMS và bấm lại nút ở dòng đó. LMS nhận email mới và nhật ký ghi một hồ sơ được cập nhật.

## Thêm sinh viên mới

Mở danh sách Academic và bấm **Thêm sinh viên**. Nhập mã chưa có (ví dụ `SV011`), họ tên và email, rồi bấm **Lưu sinh viên**. Academic hiển thị hồ sơ mới ngay. Bấm **Đồng bộ** ở dòng sinh viên vừa thêm, kiểm tra trạng thái **Đã tạo** trong nhật ký, rồi tải lại danh sách LMS để thấy hồ sơ mới. Để giữ đúng số lượng trong bảng kiểm thử ở trên, thực hiện ca này sau các ca dùng 10 hồ sơ mẫu.

## Chỉnh sửa hồ sơ và xóa toàn bộ

- Chọn **Chỉnh sửa** ở một dòng để sửa mã sinh viên, họ tên và email trong Academic. Bấm **Đồng bộ** ở dòng đã sửa để gửi hồ sơ sang LMS. Khi đổi mã, LMS nhận mã mới và bỏ bản sao theo mã cũ trong cùng một lần cập nhật.
- Chọn **Xóa toàn bộ sinh viên** và xác nhận để xóa danh sách trong Academic. Bấm **Đồng bộ tất cả sang LMS** để gửi lệnh xóa các bản sao tương ứng. Nếu LMS đang tắt, Academic lưu các yêu cầu xóa để có thể chạy lại sau. Nhật ký ghi kết quả theo từng mã sinh viên.
- Hai ứng dụng nạp 10 hồ sơ mẫu khi tạo bảng lần đầu. Muốn chạy lại với dữ liệu mẫu, dùng một bản sao mã nguồn trong thư mục mới với cơ sở dữ liệu mới.

## Cơ chế tích hợp

```text
Academic → đọc hồ sơ từ academic.db
         → PUT /api/students/<student_id>/profile → LMS → ghi lms.db
         ← phản hồi HTTP và trạng thái xử lý
         → ghi nhật ký trong academic.db
```

Academic là nguồn có thẩm quyền với mã sinh viên, họ tên và email hồ sơ vì đây là nơi quản lý và cập nhật thông tin sinh viên. LMS dùng bản sao để phục vụ việc học và tự quản lý dữ liệu học tập của mình. Hai hệ thống đối chiếu theo `student_id`, một mã ổn định khi email thay đổi.

Kết nối qua HTTPS cho phép Academic gửi yêu cầu và nhận phản hồi từ LMS. Tích hợp còn cần quy tắc về mã định danh, quyền sở hữu dữ liệu, trường được cập nhật và cách xử lý lỗi. Trong ví dụ này, dữ liệu bị lệch khi Academic đổi email và LMS chưa áp dụng thay đổi.

API của LMS tạo hồ sơ khi mã sinh viên chưa có và cập nhật khi hồ sơ đã có nhưng khác dữ liệu nhận được. Gửi lại cùng hồ sơ trả về `UNCHANGED`. Academic ghi kết quả từng sinh viên theo mã lần chạy và tiếp tục xử lý khi một hồ sơ lỗi. Trang **Nhật ký** cho phép mở lại các lần đồng bộ trước để đối chiếu.
