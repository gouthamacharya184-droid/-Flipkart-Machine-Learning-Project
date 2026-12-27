# Environment Variables Reference

All `.env` files are excluded from Git via `.gitignore`. Only `*.env.example` templates are committed.

---

## Frontend (`frontend/.env.example` — Vercel)

| Variable | Required | Example | Purpose |
|---|---|---|---|
| `VITE_API_BASE_URL` | **Yes (prod)** | `https://api.example.com` | Base HTTPS URL of the deployed FastAPI backend (no trailing slash). Leave empty in local Vite dev to use the `/api` proxy to `127.0.0.1:8001`. |

> Never place private keys, database URLs, or LLM secrets in any `VITE_*` variable — they are embedded into the public browser bundle.

---

## Backend (`backend/.env.example` — Render / Railway / Docker)

| Variable | Default | Purpose |
|---|---|---|
| `APP_NAME` | `Flipkart CSAT Intelligence Platform` | API title shown in OpenAPI docs |
| `APP_ENV` | `development` | Set to `production` in cloud hosting |
| `API_HOST` | `127.0.0.1` | Set to `0.0.0.0` in containers |
| `API_PORT` | `8001` | Port bound by Uvicorn (overridden by `$PORT` on PaaS hosts) |
| `DATABASE_URL` | `sqlite:///./storage/flipkart_csat.db` | SQLAlchemy DB URL; use PostgreSQL (`postgresql+psycopg2://...`) in production |
| `STORAGE_DIR` | `./storage` | Controlled storage directory for original/cleaned CSVs, ML models, and PDF reports |
| `MAX_UPLOAD_MB` | `150` | Max manual CSV upload size |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated exact allowed frontend origins |
| `DEFAULT_DATASET_SOURCE` | `google_drive` | Automatic startup source |
| `GOOGLE_DRIVE_FILE_ID` | `1EaAhfF8_HV2mAvyXHdERI1pguwtrYoLg` | Server-side Google Drive CSV ID |
| `AUTO_INITIALIZE_DEFAULT_DATASET` | `true` | Auto-sync default dataset on backend startup |
| `DEFAULT_DATASET_MAX_SIZE_MB` | `50` | Safety cap for streaming Drive download |
| `DEFAULT_DATASET_CACHE_ENABLED` | `true` | Enable persistent checksum-verified cache |
| `DEFAULT_DATASET_REFRESH_POLICY` | `check_on_startup` | `check_on_startup` or `cache_only` |
| `GOOGLE_DRIVE_TIMEOUT_SECONDS` | `60` | Stream connection/read timeout |
| `GOOGLE_DRIVE_RETRY_COUNT` | `3` | Exponential backoff retry attempts |
| `LLM_PROVIDER` | `none` | Optional (`none`, `openai`, `gemini`, etc.) |
| `LLM_API_KEY` | *(empty)* | Optional server-side API key; app works 100% deterministically without it |
| `LLM_MODEL` | *(empty)* | Optional LLM model name |
