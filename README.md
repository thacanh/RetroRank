# RetroRank

RetroRank là ứng dụng web phục vụ nghiên cứu xếp hạng lại phương án trong tổng hợp ngược. Benchmark Explorer dùng để tra cứu kết quả đã công bố. Checkpoint Inference chạy mô hình trên các danh sách ứng viên đã được xác minh tương thích. Hai luồng giữ nguồn kết quả và phạm vi đánh giá riêng.

## Chạy ứng dụng

Cần Docker Desktop ở chế độ Linux containers, Docker Compose v2 và PowerShell 7. Các container chạy frontend, FastAPI, MySQL 8.4 và worker CPU.

```powershell
git clone https://github.com/thacanh/RetroRank.git
cd RetroRank
pwsh -NoProfile -File scripts/setup.ps1
docker compose up --build -d --wait
docker compose ps
```

Mở [ứng dụng](http://localhost:5173) hoặc [tài liệu API](http://localhost:5173/api/docs). MySQL dùng volume riêng và Alembic tự chạy migration lúc khởi động. `setup.ps1` tạo thông tin xác thực ngẫu nhiên trong `.env` và giữ nguyên tệp đã có. Nếu đổi cổng, cập nhật cả `FRONTEND_PORT` và `APP_ORIGIN`.

Người dùng có thể đăng ký từ giao diện. Để tạo tài khoản quản trị, chạy lệnh sau với email của bạn và nhập mật khẩu tại terminal.

```powershell
docker compose exec backend python -m app.cli create-admin --email admin@example.com --display-name "Quản trị RetroRank"
```

## Nạp dữ liệu nghiên cứu

Benchmark 0.1.0 có hai tệp `code.zip` và `predictions_and_statistics.zip`. Để chạy checkpoint, chuẩn bị thêm `ranker_features.zip` và `selected_models.zip`. Tổng dung lượng bốn tệp khoảng 3,94 GB. Giữ nguyên tên tệp để trình nhập kiểm tra SHA-256 theo manifest. Nguồn và giấy phép được ghi nhận theo từng tệp. [Bản phát hành dữ liệu](https://doi.org/10.5281/zenodo.24017777)

Đặt hai tệp benchmark trong `artifacts/inbox/` hoặc đặt `ARTIFACT_INBOX` trỏ đến thư mục chứa chúng. Khi stack đã chạy, nhập dữ liệu bằng lệnh sau.

```powershell
docker compose --profile research run --rm --build importer python -m app.benchmark.cli verify --version 0.1.0
docker compose --profile research run --rm importer python -m app.benchmark.cli import --version 0.1.0
```

Khi đã có đủ bốn tệp trong `artifacts/inbox/`, có thể khởi động, nhập benchmark và cài checkpoint bằng một lệnh.

```powershell
pwsh -NoProfile -File scripts/start.ps1 -Build -ArtifactInbox .\artifacts\inbox
```

## Sử dụng

- **Benchmark Explorer** hiển thị kết quả đã lưu theo tập ứng viên, giao thức và nhóm phản ứng. Mở Reaction Explorer để tra cứu mã phản ứng và xem thứ hạng.
- **Checkpoint Inference** chạy mô hình Uni-Mol trên tập Historical Primary, seed 42, với những danh sách ứng viên đã xác minh. Worker xử lý tác vụ trong nền và lưu kết quả về MySQL.
- **Phân tích thứ hạng** hiển thị dịch chuyển hạng, cấu trúc 2D và các đặc trưng đã lưu nếu có. Điểm mô hình được dùng để sắp hạng.
- **Quản trị** quản lý tài khoản, phiên, mô hình và kiểm tra nhật ký hoạt động.

## Vận hành và kiểm thử

Kiểm tra [liveness](http://localhost:5173/api/v1/health/live) và [readiness](http://localhost:5173/api/v1/health/ready). Khi dịch vụ chưa sẵn sàng, xem `docker compose ps -a` và `docker compose logs --tail 80 mysql migrate backend worker`. Dùng `docker compose stop` khi muốn dừng stack và giữ dữ liệu.

Frontend dùng TypeScript, ESLint và Vitest.

```powershell
cd frontend
npm ci
npm run lint
npm run typecheck
npm test
npm run build
```

Backend dùng Ruff và Pytest. Cấu hình `compose.test.yaml` dùng dự án và schema MySQL riêng.

```powershell
$testCompose = @('compose', '-p', 'retrorank-m1-test', '-f', 'compose.yaml', '-f', 'compose.test.yaml', '--profile', 'testing')
docker @testCompose up -d --wait mysql
docker @testCompose run --rm --build migrate
docker @testCompose run --rm --build backend-tests ruff check --no-cache app alembic tests
docker @testCompose run --rm backend-tests python -m pytest -q tests/test_units.py tests/test_mysql_api.py
```

## Nguồn nghiên cứu

Dữ liệu 0.1.0 được đối chiếu với commit `d7c671f442717d8b38f7c5592171c2a6f9b24e9c`. Model và dữ liệu được quản lý riêng theo manifest. [Kho nghiên cứu](https://github.com/thacanh/candidate-pool-retro-reranking) · [Giấy phép RDKit](https://github.com/rdkit/rdkit/blob/master/license.txt)
