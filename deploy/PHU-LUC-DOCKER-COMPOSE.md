# Phụ lục: Docker Compose và nạp database

Tài liệu cho DevOps dựng lại CAVAT từ mã nguồn trên GitHub. Hướng dẫn vận hành chung (HTTPS, giọng nói, cập nhật) ở [README.md](README.md).

**Mã nguồn lấy từ git; dữ liệu nhận riêng.** Kho này công khai, còn database và kho tệp có tài khoản, lời học sinh đã nói, tài liệu và đáp án của giáo viên, nên không nằm trong git. Chủ dự án gửi chúng qua kênh riêng.

## A. Thành phần trong `docker-compose.yml`

| Service | Image | Cổng ra ngoài | Volume | Vai trò |
|---|---|---|---|---|
| `app` | dựng từ `Dockerfile` (`cavat-app`) | `${PORT:-8080}` → 8000 | `app-data` (`/data/storage`), `./db-dump` (`/dump`, chỉ đọc) | Web và API cùng một cổng |
| `mongo` | `mongo:7.0` | không | `mongo-data` | Database `cavat_prod`, có mật khẩu |
| `voice` | dựng từ `services/voice/Dockerfile` (`cavat-voice`) | không | `voice-models` | Giọng đọc VieNeu-TTS trên CPU |
| `https` (profile `https`) | `caddy:2` | 80, 443 | `caddy-data`, `caddy-config` | HTTPS, cần cho micro trình duyệt |

`app` chỉ khởi động sau khi `mongo` khỏe.

## B. Biến môi trường (`.env` ở thư mục gốc)

| Biến | Bắt buộc | Ai đặt |
|---|---|---|
| `MONGO_PASSWORD`, `AUTH_SECRET`, `ADMIN_PASSWORD` | có | `sh deploy/setup.sh` sinh ngẫu nhiên, hoặc có sẵn trong gói dữ liệu |
| `GROQ_API_KEY` | có | khóa Groq (mô hình gia sư và nhận dạng giọng nói) |
| `GEMINI_API_KEY` | không | thiếu thì mất OCR và tạo vector |
| `TAVILY_API_KEY` | không | tra cứu lý thuyết ngoài tài liệu |
| `PORT`, `DOMAIN`, `TTS`, `VIENEU_VOICE` | không | cổng, tên miền HTTPS, giọng đọc (`TTS=off` dùng giọng trình duyệt) |
| Các biến còn lại (`TUTOR_MODELS`, `TUTOR_CHOOSER`, `MAX_LLM_CALLS_*`…) | không | mặc định ghi trong `docker-compose.yml` và `.env.example` |

`.env` chứa khóa và mật khẩu: không commit. Không đổi `MONGO_PASSWORD` sau khi volume `mongo-data` đã khởi tạo, không đổi `AUTH_SECRET` nếu không muốn mọi người bị đăng xuất.

## C. Dựng lại từ git

Cần Docker Engine, Compose v2, Python 3 (chỉ cho cách 1), Internet và khoảng 10 GB đĩa.

```sh
git clone https://github.com/minhvuogdzz/EduAISupport.git
cd EduAISupport
```

### Cách 1: có gói dữ liệu kèm cấu hình (khuyên dùng)

Chủ dự án gửi một tệp `cavat-handoff-….tar.gz`. Đặt nó ở thư mục gốc rồi chạy:

```sh
python3 deploy/unpack_handoff.py cavat-handoff-latest.tar.gz
docker compose build --pull
sh deploy/import.sh
```

Lệnh đầu đặt `.env`, `db-dump/cavat-db.tar.gz`, `db-dump/cavat-storage.tar.gz` và `db-dump/SHA256SUMS` vào đúng chỗ, và từ chối ghi đè tệp đã có mà khác nội dung. Gói đầy đủ (kèm mã nguồn) thì giải nén vào thư mục mới, không cần `git clone` và không cần lệnh đầu.

### Cách 2: tự dùng khóa API, chỉ nhận dữ liệu

Chủ dự án gửi ba tệp `cavat-db.tar.gz`, `cavat-storage.tar.gz`, `SHA256SUMS`.

```sh
sh deploy/setup.sh
# mở .env, điền GROQ_API_KEY (và GEMINI_API_KEY nếu có)
cp /đường/dẫn/cavat-db.tar.gz /đường/dẫn/cavat-storage.tar.gz /đường/dẫn/SHA256SUMS db-dump/
docker compose build --pull
sh deploy/import.sh
```

## D. Nạp database (`deploy/import.sh` làm gì)

1. Kiểm SHA-256 của hai tệp.
2. Dừng `app`, khởi động `mongo` và chờ khỏe.
3. Đọc thử cả hai tệp (`--dry-run`), chưa ghi gì.
4. Nạp database bằng `cavat.restore` rồi nạp kho tệp bằng `cavat.storage_transfer restore`; tạo lại index và đối chiếu số bản ghi của từng collection với `manifest.json`.
5. Khởi động `app` và `voice`, chờ khỏe (lần đầu tối đa 15 phút vì tải mô hình giọng đọc).

Tệp database là JSONL nén (mỗi collection một tệp và `manifest.json`), không phải `mongodump`. Lệnh nạp **từ chối database đã có dữ liệu**. Chỉ chạy `import.sh` một lần, ở lần đầu.

Muốn nạp lại database trên server đã có dữ liệu thì sao lưu trước (mục E), rồi chạy tay. `--replace` xóa các collection có trong tệp nạp và thay bằng dữ liệu của tệp, nên mọi buổi học mới hơn tệp đó sẽ mất:

```sh
docker compose stop app
docker compose run --rm --no-deps app python -m cavat.restore /dump/cavat-db.tar.gz --replace
docker compose up -d app
```

Tệp trong `db-dump/` phải đọc được bởi user `10001` trong container (`import.sh` tự xử lý bằng cách chép tạm với quyền root).

## E. Sao lưu trên server

```sh
docker compose exec app python -m cavat.backup --archive /data/storage/backups/cavat-db.tar.gz
docker compose cp app:/data/storage/backups/cavat-db.tar.gz ./cavat-db-backup.tar.gz
```

Đặt tên khác nhau cho mỗi lần (lệnh không ghi đè tệp đã có). Sao lưu cả volume `app-data` vì tệp trên không chứa tài liệu gốc và âm thanh. Hai lệnh này chưa chạy trong CI.

## F. Kiểm tra sau khi dựng

```sh
docker compose ps
curl -fsS http://localhost:8080/health
curl -fsS http://localhost:8080/health/db
```

Mở `http://<server>:8080`, đăng nhập quản trị bằng `ADMIN_PASSWORD` trong `.env`. `docker compose down` giữ dữ liệu; **`docker compose down -v` xóa toàn bộ.**

CI chạy đúng `docker compose build --pull` và `sh deploy/import.sh` trên Linux với dữ liệu giả, mỗi PR.

## G. Phía chủ dự án: tạo gói dữ liệu

Trên máy có `services/api/.env` trỏ đúng database nguồn, dừng các buổi học trong lúc xuất:

```sh
make db-pack
make storage-pack
services/api/.venv/bin/python deploy/prepare_handoff.py db-dump/cavat-db-<mốc>.tar.gz db-dump/cavat-storage-<mốc>.tar.gz --include-source
```

`--include-source` yêu cầu mọi thay đổi đã commit; bỏ cờ này thì gói chỉ có cấu hình và dữ liệu (dùng cho cách 1 sau `git clone`). Gửi gói qua kênh chỉ người nhận đọc được: **không để liên kết "ai có liên kết cũng xem được"**, vì trong gói có khóa API, mật khẩu và dữ liệu học sinh.
