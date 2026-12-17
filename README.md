# RetroRank

RetroRank là ứng dụng web phục vụ dự đoán và xếp hạng lại phương án tiền chất trong bài toán tổng hợp ngược một bước (one-step retrosynthesis).

Hệ thống kết hợp hai luồng tách biệt rõ nguồn kết quả:

- **Kho kết quả nghiên cứu (`BENCHMARK_REPLAY`)**: tra cứu trực tiếp các phản ứng USPTO-50K đã công bố, đối chiếu thứ hạng gốc của bộ sinh, mô hình cơ sở (Prior + 2D) và mô hình mở rộng bằng biểu diễn Uni-Mol theo từng seed huấn luyện (42–61).
- **Dự đoán trực tiếp và xếp hạng lại (`LIVE_MODEL`)**: với cấu trúc nằm ngoài kho công bố, hệ thống gọi **AiZynthFinder (USPTO ONNX)** để sinh tối đa 10 phương án tiền chất một bước, sau đó trích xuất đặc trưng 2D (RDKit) và biểu diễn nguyên tử 3D (**Uni-Mol v1**) để xếp hạng lại trực tiếp bằng cả hai mô hình **Baseline** và **Uni-Mol** (`historical-primary-42`). Kết quả được lưu đệm trên MySQL theo khóa toàn vẹn SHA-256.

## Kiến trúc dịch vụ

Ứng dụng chạy bằng Docker Compose gồm các thành phần chính:

| Dịch vụ | Công nghệ | Vai trò |
| --- | --- | --- |
| `frontend` | React, TypeScript, Vite, RDKit.js WASM, Nginx | Giao diện tiếng Việt, vẽ/chuẩn hóa cấu trúc 2D trên trình duyệt và proxy `/api/` |
| `backend` | FastAPI, SQLAlchemy, Alembic, Argon2id | Xác thực phiên (HttpOnly cookie + CSRF), phân quyền `USER`/`ADMIN`, tra cứu benchmark, quản lý cache dự đoán |
| `live-model` | Python 3.12, AiZynthFinder 4.4.1, ONNX Runtime, RDKit, PyTorch CPU | Chạy nội bộ (không truy cập Internet): sinh phương án tiền chất và xếp hạng lại bằng Baseline + Uni-Mol |
| `worker` | Python 3.13, PyTorch CPU | Xử lý các tác vụ suy luận checkpoint nền trên dữ liệu cố định |
| `mysql` | MySQL 8.4 (InnoDB, `utf8mb4`) | Lưu tài khoản, phiên, nhật ký kiểm toán, dữ liệu benchmark rút gọn và bộ nhớ đệm dự đoán |
| `migrate` | Alembic | Tự động áp dụng lược đồ CSDL (hiện tại `0005_live_rerank`) khi khởi động |

## Yêu cầu môi trường

- Docker Desktop (chế độ Linux containers) và Docker Compose v2
- PowerShell 7 (`pwsh`) trên Windows (hoặc shell tương đương trên Linux/macOS)
- RAM cấp cho Docker tối thiểu 4 GB (khuyến nghị 6–8 GB khi chạy đồng thời `live-model` và `worker`)

## Cài đặt và chạy ứng dụng

### 1. Khởi tạo cấu hình

```powershell
git clone https://github.com/thacanh/RetroRank.git
cd RetroRank
pwsh -NoProfile -File scripts/setup.ps1
```

`setup.ps1` tự sinh mật khẩu CSDL và khóa phiên ngẫu nhiên vào tệp `.env` (không ghi đè nếu `.env` đã tồn tại). Nếu đổi cổng mặc định `5173`, cập nhật đồng bộ `FRONTEND_PORT` và `APP_ORIGIN` trong `.env`.

### 2. Chuẩn bị tệp mô hình cho Live Prediction và Rerank

Các trọng số và dữ liệu lớn được giữ ngoài Git. Trước khi bật profile `live`, đặt các tệp sau đúng vị trí (runtime sẽ kiểm tra SHA-256 khi khởi động):

- **AiZynthFinder USPTO** trong `artifacts/live-model/`:
  - `uspto_model.onnx` (`bd0a3cb74cd7068de474c8fb789a00a66bc42c75636d66510ccac585ebe928f8`)
  - `uspto_templates.csv.gz` (`a4f1945e90cfa195538320833d68aed38f14e2fcc2f8afb5d958bc920edcafbe`)
- **Uni-Mol v1 pretrained** (từ [dptech/Uni-Mol-Models](https://huggingface.co/dptech/Uni-Mol-Models)) trong `artifacts/live-model/unimol/`:
  - `mol.dict.txt` (`94135cb9a9198f988de684cb61e2c372882a3bd59b8320effbae704c38057127`)
  - `mol_pre_no_h_220816.pt` (`da27196af09a8c6d089e10b7764b6a716bcc33da227fc118f5b45b0e484585e9`)
- **Checkpoint xếp hạng lại** `historical-primary-42` trong `artifacts/checkpoint/historical-primary-42/`:
  - `baseline.pt`, `baseline.npz`, `augmented.pt`, `augmented.npz` (trích từ gói `selected_models.zip` của release `0.1.0`).

### 3. Khởi động hệ thống

```powershell
docker compose --profile live up --build -d --wait
docker compose ps
```

Mở ứng dụng tại [http://localhost:5173](http://localhost:5173) hoặc tài liệu OpenAPI tại [http://localhost:5173/api/docs](http://localhost:5173/api/docs).

Để tạo tài khoản quản trị đầu tiên:

```powershell
docker compose exec backend python -m app.cli create-admin --email admin@example.com --display-name "Quản trị RetroRank"
```

### 4. Nạp dữ liệu nghiên cứu (Release 0.1.0)

Dữ liệu benchmark công bố tại [Zenodo 10.5281/zenodo.24017777](https://doi.org/10.5281/zenodo.24017777) gồm:
- `code.zip` và `predictions_and_statistics.zip` (dữ liệu benchmark & thứ hạng công bố)
- `ranker_features.zip` và `selected_models.zip` (đặc trưng và checkpoint cho suy luận/xác minh)

Đặt các tệp vào `artifacts/inbox/` (giữ nguyên tên tệp để kiểm tra SHA-256 theo manifest), sau đó chạy:

```powershell
docker compose --profile research run --rm --build importer python -m app.benchmark.cli verify --version 0.1.0
docker compose --profile research run --rm importer python -m app.benchmark.cli import --version 0.1.0
```

Hoặc khởi động, nhập benchmark và cài checkpoint bằng một lệnh khi đã đủ bốn tệp:

```powershell
pwsh -NoProfile -File scripts/start.ps1 -Build -ArtifactInbox .\artifacts\inbox
```

## Các chức năng chính

- **Dự đoán tiền chất (`/live-prediction`)**: hỗ trợ nhập tên thông dụng/IUPAC (tra danh mục nội bộ và PubChem), nhập SMILES hoặc vẽ cấu trúc 2D. Hệ thống ưu tiên trả kết quả đã lưu (`BENCHMARK_REPLAY`) nếu sản phẩm có trong kho; với cấu trúc mới, AiZynthFinder sinh tối đa 10 phương án tiền chất và hai mô hình Baseline + Uni-Mol xếp hạng lại ngay trên danh sách đó, hiển thị hạng gốc, hạng từng mô hình, độ dịch chuyển hạng, điểm xếp hạng và mã SHA-256 truy nguyên.
- **Khám phá mẫu (`/samples`)**: tìm kiếm phản ứng theo mã hoặc SMILES, chuyển đổi seed huấn luyện (42–61) để đối chiếu thứ hạng đã công bố và xem danh sách các tập ứng viên rút gọn (Compact).
- **Quản trị (`/admin`)**: quản lý tài khoản người dùng (khóa/mở khóa, thu hồi phiên), xem nhật ký kiểm toán, danh mục artifact/mô hình và trạng thái hệ thống.

## Kiểm thử và vận hành

Kiểm tra trạng thái dịch vụ qua [liveness](http://localhost:5173/api/v1/health/live) và [readiness](http://localhost:5173/api/v1/health/ready). Khi cần dừng stack mà vẫn giữ dữ liệu MySQL, dùng `docker compose stop`.

### Kiểm thử Frontend (ESLint, TypeScript, Vitest, Vite build)

```powershell
cd frontend
npm ci
npm run lint
npm run typecheck
npm test
npm run build
```

### Kiểm thử Backend & tích hợp MySQL 8.4

Cấu hình `compose.test.yaml` tạo dự án Docker và CSDL MySQL 8.4 riêng biệt để không ảnh hưởng dữ liệu chính:

```powershell
$testCompose = @('compose', '-p', 'retrorank-test', '-f', 'compose.yaml', '-f', 'compose.test.yaml', '--profile', 'live', '--profile', 'testing')
docker @testCompose up -d --wait mysql migrate live-model backend frontend
docker @testCompose run --rm --build backend-tests sh -ec "ruff check --no-cache app alembic tests && alembic check && python -m pytest -q -o cache_dir=/tmp/pytest tests/test_units.py tests/test_structure_names.py tests/test_mysql_api.py"
docker @testCompose down -v
```

## Phạm vi khoa học và nguồn gốc

- **Phân tách nguồn kết quả**: `BENCHMARK_REPLAY` phản ánh các thứ hạng đã khóa trong giao thức thực nghiệm của bộ dữ liệu USPTO-50K; còn bước xếp hạng lại trực tiếp sau AiZynthFinder áp dụng checkpoint đóng băng `historical-primary-42` (không refit normalizer) lên danh sách ứng viên mới, điểm đầu ra chỉ dùng để sắp thứ tự (chưa hiệu chuẩn thành xác suất) và có thể chịu ảnh hưởng của lệch phân phối điểm ưu tiên (prior shift).
- **Nguồn nghiên cứu**: dữ liệu `0.1.0` đối chiếu với commit `d7c671f442717d8b38f7c5592171c2a6f9b24e9c` tại [candidate-pool-retro-reranking](https://github.com/thacanh/candidate-pool-retro-reranking).
- **Thành phần bên thứ ba**: [AiZynthFinder](https://github.com/MolecularAI/aizynthfinder), [Uni-Mol](https://github.com/deepmodeling/Uni-Mol) (MIT, DP Technology), [RDKit](https://github.com/rdkit/rdkit/blob/master/license.txt) (BSD-3-Clause), PyTorch, FastAPI và React.
