# VisionMind AI 2.0

Inference-only web application for **An Intelligent Multimodal Video Understanding and Autonomous Visual Reasoning System Using Deep Learning Vision Transformers and Spatiotemporal Learning**. It combines a Django REST Framework API, PostgreSQL database, dedicated serialized inference worker, and React/Vite/Tailwind frontend with the notebook-adapted multimodal AI engine and custom skeleton spatiotemporal transformer.

- **Frontend:** `https://visionmind-ai.online` (`www.` redirects to apex)
- **Backend API:** `https://api.visionmind-ai.online`
- **Target VPS:** Ubuntu (`server.visionmind-ai.com`) — 4 fair-share vCPU, 8 GB dedicated RAM, 100 GB NVMe Gen4, 1 Gbps BDIX (CPU-only)

## Project structure

```text
VisionMind-AI/
├── .env                  # Private runtime & build config (gitignored; see .env.example)
├── .env.example          # Environment variable template
├── .gitignore
├── nginx.conf            # Nginx reverse proxy & static frontend config
├── README.md
├── backend/
│   ├── configure_db.py   # Interactive PostgreSQL setup (writes root .env)
│   ├── engine.py         # Multimodal video inference engine
│   ├── skeleton.py       # UTD-MHAD ST-Transformer inference
│   ├── manage.py
│   ├── requirements.txt  # Backend + AI dependencies (all merged)
│   ├── checkpoints/      # Trained .pt model weights
│   ├── media/            # Private uploaded files & retrieval context (gitignored)
│   ├── visionmind/       # settings.py, urls.py, wsgi.py, cors.py
│   └── analysis/         # models, views, serializers, storage, tests, run_worker
└── frontend/
    ├── index.html
    ├── package.json
    ├── vite.config.js    # Reads VITE_* from root .env (envDir: '..')
    ├── src/
    └── dist/             # Production build served by Nginx (or Django)
```

## Requirements

- **Server:** Ubuntu 22.04/24.04 (4 vCPU / 8 GB RAM / 100 GB NVMe recommended minimum), Python 3.11 or 3.12, Node.js 22 LTS (or compatible LTS), PostgreSQL 14+, Nginx, Certbot.
- **Local dev (optional):** Windows 10/11 or Linux, Python 3.11/3.12, Node.js 22 LTS, PostgreSQL 14+.
- **Internet:** Required for initial dependency installation and first-time Hugging Face model downloads.
- **Trained checkpoints:** Stored inside `backend/checkpoints/` (or point to an external folder with `VISIONMIND_CHECKPOINT_DIR` in root `.env`):
  - `ucf101_full_videomae_optimized_v2.pt`
  - `dcsass_full_videomae_optimized_v2.pt`
  - `utd_mhad_sttransformer_optimized_v2.pt`

## Environment & domain configuration

All backend and frontend configuration lives in a single **root `.env`** file (there are no `.env` files inside `backend/` or `frontend/`). Copy `.env.example` to `.env` and fill in your secrets.

| Variable | Default / Example | Purpose |
|---|---|---|
| `DB_HOST` | `127.0.0.1` | PostgreSQL host |
| `DB_PORT` | `5432` | PostgreSQL port |
| `DB_NAME` | `visionmind` | PostgreSQL database name |
| `DB_USER` | `visionmind_app` | PostgreSQL role |
| `DB_PASSWORD` | *(strong secret)* | PostgreSQL password |
| `DJANGO_SECRET_KEY` | *(strong secret)* | Django signing key |
| `VISIONMIND_CPU` | `1` | Force CPU-only inference (`1` for CPU-only VPS) |
| `VISIONMIND_OFFLINE` | `0` | Set `1` to require already-cached Hugging Face models |
| `VISIONMIND_CHECKPOINT_DIR` | *(optional)* | External folder containing the three `.pt` checkpoints |
| `DJANGO_ALLOWED_HOSTS` | `api.visionmind-ai.online,visionmind-ai.online,127.0.0.1,localhost` | Allowed HTTP `Host` headers |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://visionmind-ai.online,https://api.visionmind-ai.online` | Trusted origins for CSRF checks |
| `DJANGO_CORS_ALLOWED_ORIGINS` | `https://visionmind-ai.online` | Allow-listed origins for `backend/visionmind/cors.py` |
| `DJANGO_COOKIE_DOMAIN` | `.visionmind-ai.online` | Shared cookie domain so frontend reads `csrftoken` and sends cookies to API |
| `DJANGO_COOKIE_SECURE` | `1` | Require HTTPS for session and CSRF cookies |
| `VITE_API_BASE_URL` | `https://api.visionmind-ai.online` | Build-time API origin read by Vite (`envDir: '..'`); empty for same-origin `/api` proxy |

- Only `VITE_*` variables are exposed to the frontend bundle; backend secrets (`DB_PASSWORD`, `DJANGO_SECRET_KEY`) are never bundled.
- Changing `VITE_API_BASE_URL` requires rebuilding the frontend (`npm --prefix frontend run build`).
- Django trusts `X-Forwarded-Proto` and `X-Forwarded-Host` (`SECURE_PROXY_SSL_HEADER`, `USE_X_FORWARDED_HOST`) behind Nginx.
- `backend/configure_db.py` writes to root `.env` and preserves `VISIONMIND_CHECKPOINT_DIR`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DJANGO_CORS_ALLOWED_ORIGINS`, `DJANGO_COOKIE_DOMAIN`, `DJANGO_COOKIE_SECURE`, and `VITE_API_BASE_URL`.

## Production deployment (Ubuntu VPS)

### 1. DNS & system packages

Point DNS `A` records for `visionmind-ai.online`, `www.visionmind-ai.online`, and `api.visionmind-ai.online` to the VPS public IP (`server.visionmind-ai.com`).

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip postgresql nginx certbot python3-certbot-nginx git
```

Install Node.js 22 LTS if not already installed (e.g., via NodeSource).

### 2. Swap file (recommended for 8 GB RAM)

```bash
sudo fallocate -l 4G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

### 3. Upload project & checkpoints

Place the repository at `/var/www/VisionMind-AI` (excluding local `.venv`, `frontend/node_modules`, and dev `.env`). Confirm the three `.pt` checkpoints are present in `/var/www/VisionMind-AI/backend/checkpoints/` (or set `VISIONMIND_CHECKPOINT_DIR`).

### 4. PostgreSQL database

```sql
CREATE ROLE visionmind_app LOGIN PASSWORD 'REPLACE_WITH_STRONG_PASSWORD';
CREATE DATABASE visionmind OWNER visionmind_app;
```

Run `CREATE DATABASE` as a standalone statement. Never commit real credentials to version control.

### 5. Backend virtualenv & Gunicorn

Install CPU-only PyTorch first so `pip` does not download CUDA wheels on the CPU-only VPS, then install `requirements.txt` (which includes both Django and AI dependencies) and `gunicorn`:

```bash
cd /var/www/VisionMind-AI/backend
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install "torch>=2.6,<3" --index-url https://download.pytorch.org/whl/cpu
.venv/bin/pip install -r requirements.txt gunicorn
```

Create `/var/www/VisionMind-AI/.env` from `.env.example` with a strong `DB_PASSWORD` and generated `DJANGO_SECRET_KEY`:

```bash
.venv/bin/python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Apply migrations and verify configuration:

```bash
.venv/bin/python manage.py migrate
.venv/bin/python manage.py check
```

### 6. Build frontend

```bash
cd /var/www/VisionMind-AI/frontend
npm install
npm run build
```

This creates `/var/www/VisionMind-AI/frontend/dist` with `VITE_API_BASE_URL=https://api.visionmind-ai.online` baked in from root `.env`.

### 7. `systemd` services (API + inference worker)

Tuned for 4 fair-share vCPU and 8 GB RAM so inference stays responsive without starving Nginx, Gunicorn, or PostgreSQL.

`/etc/systemd/system/visionmind-api.service`:

```ini
[Unit]
Description=VisionMind AI Django API (Gunicorn)
After=network.target postgresql.service

[Service]
User=www-data
Group=www-data
WorkingDirectory=/var/www/VisionMind-AI/backend
ExecStart=/var/www/VisionMind-AI/backend/.venv/bin/gunicorn visionmind.wsgi:application --bind 127.0.0.1:8000 --workers 2 --threads 4 --timeout 300 --max-requests 500 --max-requests-jitter 50
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

`/etc/systemd/system/visionmind-worker.service`:

```ini
[Unit]
Description=VisionMind AI Inference Worker
After=network.target postgresql.service

[Service]
User=www-data
Group=www-data
WorkingDirectory=/var/www/VisionMind-AI/backend
Environment=OMP_NUM_THREADS=3
Environment=MKL_NUM_THREADS=3
Nice=10
MemoryHigh=5G
ExecStart=/var/www/VisionMind-AI/backend/.venv/bin/python manage.py run_worker
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Ensure `www-data` can read `.env`, `checkpoints/`, and read/write `backend/media/`, then enable and start both services:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now visionmind-api visionmind-worker
sudo systemctl status visionmind-api visionmind-worker
```

### 8. Nginx & SSL (Let's Encrypt)

Copy the root `nginx.conf` to `/etc/nginx/sites-available/visionmind-ai.conf` and symlink it into `/etc/nginx/sites-enabled/`. Ensure your TLS certificates exist before enabling the `443` blocks (for first-time issuance, use Certbot):

```bash
sudo certbot --nginx -d visionmind-ai.online -d www.visionmind-ai.online -d api.visionmind-ai.online
sudo nginx -t
sudo systemctl reload nginx
```

Key behaviors in `nginx.conf`:
- Redirects HTTP → HTTPS and `www.visionmind-ai.online` → `https://visionmind-ai.online`.
- Serves `/var/www/VisionMind-AI/frontend/dist` with immutable caching for `/assets/`, `no-cache` for `/index.html`, gzip, security headers, and SPA fallback.
- Proxies `/api/` on `api.visionmind-ai.online` to `127.0.0.1:8000` with `client_max_body_size 510m`, `300s` timeouts, `X-Forwarded-Proto`/`X-Forwarded-Host`, and `proxy_intercept_errors off`.
- Does not add duplicate `Access-Control-*` headers (handled by Django's `backend/visionmind/cors.py`).
- Blocks dotfiles (`.env`, `.git`, etc.) and returns `404` for non-`/api/` paths on `api.visionmind-ai.online` so `backend/media/` is never exposed.
- On Nginx 1.25.1+, replace `listen 443 ssl http2;` with `listen 443 ssl;` + `http2 on;` if you want to silence deprecation warnings.

## Local development (PowerShell on Windows)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install "torch>=2.6,<3" --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe configure_db.py
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py check
```

For **plain local HTTP** (`http://127.0.0.1:8000` or Vite dev server on `http://127.0.0.1:5173`), temporarily set in root `.env`:

```env
DJANGO_COOKIE_DOMAIN=
DJANGO_COOKIE_SECURE=0
VITE_API_BASE_URL=
```

Build and run backend (Terminal 1):

```powershell
cd frontend
npm install
npm run build
cd ..\backend
.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --noreload
```

Run worker (Terminal 2):

```powershell
cd backend
.venv\Scripts\python.exe manage.py run_worker
```

For frontend hot reload, run `npm run dev` inside `frontend/` and open `http://127.0.0.1:5173`. Vite proxies `/api` to `http://127.0.0.1:8000` and allows `visionmind-ai.online` and `api.visionmind-ai.online` via `server.allowedHosts`. Remember to restore the HTTPS production values in `.env` and rebuild `frontend/dist` before deploying.

## Architecture

```text
React + Vite + Tailwind CSS (https://visionmind-ai.online)
       │ CORS allow-listed, session + CSRF protected API (credentials: include)
       ▼
Nginx (TLS termination, static dist, 510 MB upload proxy)
       │
       ▼
Django REST Framework (https://api.visionmind-ai.online → 127.0.0.1:8000)
       │                     │
PostgreSQL (JSONB, auth)   Private backend/media/
       │
Dedicated Django inference worker (manage.py run_worker)
       │
VideoMAE, CLIP, BLIP, YOLOS, Qwen 2.5, ST-Transformer
```

A persistent database queue plus a PostgreSQL session advisory lock ensure one worker/inference task runs at a time. No Celery or Redis is required. The worker loads and releases models sequentially on demand.

### Database schema

| Table | Purpose |
|---|---|
| `auth_user` | Accounts, password hashes, and authentication |
| `django_session` | User sessions |
| `analysis_job` | Owner, source file path, filename, kind, parameters, status, progress, timestamps, errors, and JSONB report |
| `analysis_question` | Job foreign key, question, verification preference, progress, answer JSONB, and timestamps |
| Django auth/content-type tables | Standard Django auth and migration metadata |

Action predictions, scene confidences, keyframe thumbnails/captions, detected objects, summary, temporal continuity, and anomaly scores are stored in the JSONB report. Raw uploaded files and NumPy retrieval embeddings stay in `backend/media/` and are never exposed via a public URL. Every job, question, and report endpoint filters by authenticated owner.

### API routes

| Method | Endpoint |
|---|---|
| `GET` | `/api/auth/me/` |
| `POST` | `/api/auth/register/` |
| `POST` | `/api/auth/login/` |
| `POST` | `/api/auth/logout/` |
| `GET` | `/api/status/` |
| `GET` / `POST` | `/api/jobs/` |
| `GET` / `DELETE` | `/api/jobs/<uuid>/` |
| `POST` | `/api/jobs/<uuid>/ask/` |
| `GET` | `/api/jobs/<uuid>/report/` |

Registration and login are CSRF-protected; authenticated writes use DRF `SessionAuthentication` + CSRF. Cross-origin calls from `https://visionmind-ai.online` to `https://api.visionmind-ai.online` are handled by `backend/visionmind/cors.py` (`OPTIONS` preflight `204`, `Access-Control-Allow-Credentials: true`, `Content-Type, X-CSRFToken`, `Vary: Origin`) with shared `.visionmind-ai.online` `SameSite=Lax` `Secure` cookies.

## Notebook implementation mapping

| Notebook component | App implementation |
|---|---|
| Video I/O + preprocessing | OpenCV sampling; 16-frame VideoMAE input, 256 short side, center crop 224, ImageNet normalization |
| UCF101 and DCSASS | Fine-tuned checkpoint state dicts and stored class names |
| Kinetics-400 | Optional pretrained VideoMAE |
| DCSASS anomaly | `1 − P(normal)` |
| CLIP ViT | Scene classification, image/text embeddings, adaptive shot-change threshold, Q&A retrieval |
| KMeans | Representative keyframe selection |
| BLIP | Captions for sampled and retrieved frames |
| YOLOS tiny | Object detection, threshold `0.70` |
| Qwen 2.5 1.5B | Optional evidence summary, retrieval-based answers, and optional model self-verification |
| UTD-MHAD ST-Transformer | Factorized spatial and temporal attention; 20 joints, 64 frames, 128 dims, 4 blocks, 4 heads, 27 classes, position & velocity features |

This app is inference-only (no retraining). Checkpoint loading is strict. Skeleton input must be Kinect 3D 20-joint format: MAT `d_skel` shape `(20, 3, T)` or NPY shape `(T, 20, 3)`.

## Optimizing for 8 GB RAM / 4 vCPU / 100 GB NVMe

- **Basic mode** uses color-histogram continuity (fast I/O and queue test, no semantic model).
- **Balanced mode** defaults to 16 sampled frames, 2 action segments, and 4 keyframes. Enable only the models you need.
- **Full mode** enables all compatible modules including Qwen (32 frames, 4 segments, 6 keyframes) and is slow/memory-heavy on CPU.
- **Qwen 2.5 1.5B** uses `float16` and is disabled by default; Q&A loads it on demand and requires successful CLIP embeddings.
- Public pretrained models download from Hugging Face on first use (uses international bandwidth on a BDIX VPS). Set `VISIONMIND_OFFLINE=1` afterwards to use only cached weights.
- **Storage:** OS + PostgreSQL + venv/PyTorch CPU + model cache + checkpoints consume ~15–20 GB, leaving ~80 GB on a 100 GB NVMe drive for uploaded videos (max 500 MB per upload). Delete old jobs periodically to reclaim space.

## Persistence & backup

PostgreSQL stores accounts and analysis history indefinitely until deleted. `backend/media/` holds original uploaded videos/skeletons and NumPy retrieval context. Deleting a job removes both database records and local files. Back up both PostgreSQL and `backend/media/` to preserve full history and post-restart Q&A.

## Tests & limitations

- React/Vite/Tailwind production build succeeded and verified no backend secrets are bundled in `frontend/dist/`.
- Django `manage.py check` passed; host, CORS preflight/headers, untrusted-origin rejection, CSRF origin check, and cookie domain/secure flags were verified against `api.visionmind-ai.online` and `visionmind-ai.online`.
- Integration tests in `backend/analysis/tests.py` (mocked inference, real PostgreSQL): CSRF login; unsupported upload validation; ownership/queue/history/report persistence; durable question/retrieval context. Run from `backend/` with a test-capable PostgreSQL role: `manage.py test analysis` (use `DJANGO_COOKIE_DOMAIN=` and `DJANGO_COOKIE_SECURE=0` for HTTP `testserver` if needed).
- Full live AI inference and HTTPS browser end-to-end tests require deployed checkpoints, model downloads, DNS, TLS, and a running PostgreSQL instance.
- If placing Cloudflare Proxy in front of Nginx, note that Cloudflare Free caps HTTP request bodies at 100 MB (below the app's 500 MB limit and Nginx's `510m`).
- Model predictions are estimates without calibrated risk/intent claims. Self-verification is generated by the same model, not an independent fact check.
