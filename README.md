# RetroRank v1.0.0

Nền tảng web cho đề tài xếp hạng ứng viên trong tổng hợp ngược. RetroRank gồm tài khoản, Benchmark Explorer, Checkpoint Inference cho đầu vào cố định và Ranking Analysis. Live Prediction đang chưa khả dụng.

Research artifact dùng để kiểm định là v0.1.0. Baseline và paired checkpoint chưa khả dụng.

## Khởi chạy trên Windows

Cần Docker Desktop chạy Linux containers, Docker Compose v2 trở lên có hỗ trợ `!reset` để chạy cấu hình test, và PowerShell 7 cho các script. Dùng Docker để build frontend/backend và chạy MySQL 8.4, độc lập với Python, Node và MySQL trên Windows hay repository nghiên cứu.

Khi đã có bốn ZIP nghiên cứu `code.zip`, `predictions_and_statistics.zip`, `ranker_features.zip` và `selected_models.zip`, dùng `pwsh -NoProfile -File scripts/start.ps1 -Build -ArtifactInbox <thư-mục-ZIP>` để xác minh và cài benchmark cùng checkpoint. Bốn ZIP tải về chiếm gần 3,94 GB, ngoài dung lượng Docker images, MySQL và cache.

Để chỉ khởi động nền tảng, chạy các lệnh sau.

```powershell
docker version
docker compose version
pwsh -NoProfile -File scripts/setup.ps1
docker compose up --build -d --wait
docker compose ps
```

Script tạo `.env` với credentials ngẫu nhiên, giữ nguyên file nếu đã tồn tại. Có thể cấu hình thủ công dựa trên `.env.example`. `DB_PASSWORD` dùng 24–128 ký tự ASCII chữ/số để init MySQL. `SESSION_HMAC_KEY` ít nhất 32 byte và phải ổn định qua restart. Giữ `APP_ORIGIN` khớp origin trình duyệt. Nếu 5173 bận, chọn cổng khác khi tạo file lần đầu với `-FrontendPort`, hoặc chỉnh đồng thời `FRONTEND_PORT` và `APP_ORIGIN` trong file cá nhân.

- Ứng dụng tại [localhost:5173](http://localhost:5173).
- OpenAPI tại [Swagger UI](http://localhost:5173/api/docs) và [JSON](http://localhost:5173/api/openapi.json).
- Kiểm tra [liveness](http://localhost:5173/api/v1/health/live) và [readiness](http://localhost:5173/api/v1/health/ready).

## Migration và tài khoản quản trị

Compose đợi MySQL khỏe, chạy `migrate` đến Alembic head, rồi mở backend và frontend khi backend ready. Sau khi khởi chạy:

```powershell
docker compose run --rm migrate alembic current
docker compose exec backend python -m app.cli create-admin --email admin@example.com --display-name "Quản trị RetroRank"
```

Thay email bằng email bạn muốn dùng. CLI nhập mật khẩu hai lần tại terminal, sau đó đăng nhập bằng thông tin vừa tạo. Khách đăng ký từ UI nhận vai trò USER.

## Nhập release benchmark 0.1.0

Chuẩn bị `code.zip` và `predictions_and_statistics.zip` từ release nghiên cứu. Giữ nguyên tên file. Có thể đặt hai ZIP ở `artifacts/inbox/` hoặc cấu hình `ARTIFACT_INBOX` trỏ đến thư mục chứa ZIP. Trình nhập xác minh SHA-256 theo manifest đã pin. [Research release v0.1.0 trên Zenodo](https://doi.org/10.5281/zenodo.24017777)

```powershell
docker compose up --build -d --wait
docker compose --profile research run --rm --build importer python -m app.benchmark.cli verify --version 0.1.0
docker compose --profile research run --rm importer python -m app.benchmark.cli import --version 0.1.0
```

Verify và import dùng cache theo SHA-256 trong `retrorank_artifact_store`. Cùng manifest đã publish trả `SKIPPED`. Mặc định offline. Có thể thêm `--online` vào lệnh CLI để lấy đúng hai file còn thiếu từ URL Zenodo đã pin, nếu điều kiện truy cập nguồn cho phép.

Đăng nhập rồi mở Benchmark Explorer. So sánh Top-k/MRR theo protocol và cohort, chọn CI trong Hiệu ứng hoặc Transfer Analysis, tra source reaction ID trong Reaction Explorer. Detailed Results xuất CSV hoặc JSON theo bộ lọc hiện tại. ADMIN mở Artifact Registry để kiểm tra SHA-256 và import history.

- Khi `MISSING_ARTIFACT`, kiểm tra tên ZIP và `ARTIFACT_INBOX`, sau đó chạy lại verify.
- Khi `CHECKSUM_MISMATCH`, cung cấp đúng ZIP đã pin qua inbox và chạy lại verify. Lỗi validate dùng mã trong output CLI và import history.
- Khi benchmark chưa có dữ liệu, kiểm tra migration `0002_benchmark_replay` và có run `PUBLISHED`. App load từ MySQL sau restart, không cần chạy importer mỗi lần.

## Checkpoint Inference M3

Sau khi nhập benchmark 0.1.0, chuẩn bị `code.zip`, `predictions_and_statistics.zip`, `selected_models.zip` và `ranker_features.zip` từ archive đã pin. Trỏ `-Inbox` tới thư mục chứa ZIP gốc.

```powershell
pwsh -NoProfile -File scripts/setup-checkpoint.ps1 -Inbox .\artifacts\inbox
docker compose up --build -d --wait
docker compose ps
```

Harness xác minh archive, kiểm model/candidate alignment và viết bằng chứng JSON. Worker CPU dùng bundle dẫn xuất mặc định ở `artifacts/checkpoint`, mount chỉ đọc. MySQL giữ queue, results và worker heartbeat. Checkpoint chỉ khả dụng khi registry đã xác minh đúng model và có worker giữ heartbeat.

Mở **Checkpoint Inference**, chọn Historical Primary seed 42 Uni-Mol augmented rồi chọn một bản ghi đã xác minh. Trang tác vụ có trạng thái, hủy, kết quả mới, provenance và xuất CSV/JSON. Dùng Lịch sử dự đoán để mở lại hoặc ẩn job terminal của bạn. ADMIN theo dõi hiện trạng ở Model Registry, Worker Monitoring và Job Monitoring.

Khi worker không sẵn sàng, kiểm tra `docker compose logs --tail 80 worker`, trạng thái model trong registry và mount `CHECKPOINT_STORE`. Sau crash, tác vụ chưa xong chờ hết lease trước khi thử lại.

## Advanced Ranking Analysis M4

Trong **Reaction Explorer**, tìm mã phản ứng `45033` rồi chọn **Mở Checkpoint Inference**. Khi job xong, xem bảng hoặc biểu đồ dịch chuyển thứ hạng, đối chứng reference, cấu trúc 2D và feature từ cache. Lịch sử lọc theo phản ứng. CSV/JSON có thể kèm giá trị gốc và chuẩn hóa theo model đã chạy.

Backend đọc `CHECKPOINT_STORE` ở chế độ read-only để phục vụ Feature Inspection. Nếu cache thiếu, trang vẫn hiển thị kết quả đã ghi và báo lỗi tại Feature Inspection. Browser tải RDKit.js WASM cùng origin khi xem cấu trúc, với SMILES làm fallback. Baseline Historical seed 42 chưa đạt cổng đối chiếu và vẫn bị khóa.

## Cấu hình vận hành

- Stack mặc định chỉ publish frontend qua loopback. Database nằm trên network riêng. Backend debug trực tiếp dùng `docker compose -f compose.yaml -f compose.debug.yaml up -d backend`. Override debug tắt tin cậy header IP từ proxy và publish backend tại loopback 8000. Chạy lại Compose chỉ với `compose.yaml` để gỡ debug mapping.
- Adminer chỉ bật qua `docker compose --profile development up -d adminer`. Mở [localhost:8080](http://localhost:8080), server `mysql`, database `retrorank`, user `rr_app`, password từ `.env`. Sau khi dùng, chạy `docker compose --profile development stop adminer`.
- Với HTTPS qua reverse proxy do bạn kiểm soát, đặt `APP_ORIGIN` là origin HTTPS và `COOKIE_SECURE=true`, giữ host bind loopback, kiểm giới hạn đăng ký. `scripts/setup.ps1 -AppOrigin https://ten-may.example` tạo cấu hình cookie Secure và tắt signup cho file mới.
- Dừng bằng `docker compose stop` hoặc `docker compose down`. Chạy lại bằng `docker compose up --build -d --wait`. Named volume `retrorank_mysql_data` giữ tài khoản và phiên. Tránh tùy chọn `-v` trong vòng đời vận hành.
- Khi readiness lỗi, xem `docker compose ps -a`, `docker compose logs --tail 80 mysql migrate backend`. Kiểm tra migration head, hostname DB là `mysql` và `.env` khớp volume đã init. Thay biến password trong `.env` sau khi init chưa tự đổi password trong MySQL. Khôi phục cấu hình đúng hoặc dùng quy trình đổi mật khẩu DB có kiểm soát.

## Phát triển và kiểm thử

Backend dùng Pytest và Ruff. Frontend dùng Vitest, ESLint và TypeScript. Chạy `npm ci` trong `frontend/` để cài dependencies, sau đó chạy `npm run lint`, `npm run typecheck`, `npm test` hoặc `npm run build`. Tệp kiểu API sinh sẵn nằm trong `frontend/src/api/schema.ts`. Khi cần cập nhật, khởi động ứng dụng ở cổng 5173 rồi chạy `npm run api:types` trong `frontend/`.

Các kiểm thử MySQL và Playwright dùng project `retrorank-m1-test` với schema `retrorank_m1_test` và volume riêng. Tạo `.env` bằng `scripts/setup.ps1` trước khi kiểm thử. Chuẩn bị benchmark và checkpoint trong project test nếu kiểm tra các luồng nghiên cứu.

```powershell
$testCompose = @('compose', '-p', 'retrorank-m1-test', '-f', 'compose.yaml', '-f', 'compose.test.yaml', '--profile', 'testing')
docker @testCompose up -d --wait mysql
docker @testCompose run --rm --build migrate
docker @testCompose run --rm --build backend-tests ruff check --no-cache app alembic tests
docker @testCompose run --rm backend-tests python -m pytest -q tests/test_units.py
```

## Nguồn nghiên cứu và thành phần bên thứ ba

Research release v0.1.0 dùng Git commit `d7c671f442717d8b38f7c5592171c2a6f9b24e9c`. Điều kiện sử dụng được công bố theo từng artifact. Các dependencies Python, npm và Docker có phiên bản trong lockfiles và image digest. RDKit.js dùng BSD-3-Clause. [Research release trên Zenodo](https://doi.org/10.5281/zenodo.24017777) · [Thông báo giấy phép RDKit](https://github.com/rdkit/rdkit/blob/master/license.txt)
