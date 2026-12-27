# Flipkart Customer Service Satisfaction Analytics & Prediction Platform

Machine Learning and Generative AI Powered Customer Experience Intelligence — a full-stack enterprise analytics SaaS platform built with **React + TypeScript + Vite + Recharts** and **FastAPI + Pandas + Scikit-learn + XGBoost**.

**GitHub Repository:** https://github.com/gouthamacharya184-droid/-Flipkart-Machine-Learning-Project.git

---

## Key Features

- **Automatic Google Drive Dataset Integration**: Streams, validates, checksums (SHA-256), profiles, and caches the configured Flipkart CSV automatically on startup with stale-cache fallback and zero manual upload required on repeat visits.
- **Authoritative Active Dataset Sync**: `GET /api/datasets/active` serves as the backend single source of truth across all workspaces, preventing stale UUID errors and duplicate imports.
- **10 Complete Workspaces**:
  1. **Executive Overview Dashboard** — 8 dynamic KPIs & 10 Recharts visualizations (CSAT distribution, trends, channel donut, category bar, product analysis, sentiment, handling time, ranked sample-guarded agent performance).
  2. **Dataset Management** — Default Google Drive sync/cache panel, manual CSV upload, replacement, encoding/delimiter detection, profiling report, semantic column mapping editor, and preview table.
  3. **Exploratory Data Analysis (EDA)** — Numerical/categorical stats, box plots, correlation heatmap, scatter plots, missingness chart, time series, and an interactive Visualization Builder with PNG export.
  4. **Data Quality & Cleaning** — Non-destructive imputation, duplicate removal, outlier handling, before/after comparison, undo/reset, and safe CSV export.
  5. **Customer Satisfaction Intelligence** — Channel, category, subcategory, agent (sample-guarded), supervisor, manager, tenure, shift, and sentiment analysis.
  6. **ML Laboratory** — Leakage safeguards, target confirmation, stratified splitting, cross-validation, model comparison (Logistic Regression, Decision Tree, Random Forest, Gradient Boosting, XGBoost, SVM), confusion matrix, ROC-AUC, and feature importance.
  7. **Prediction Studio** — Single & batch CSV predictions strictly guarded until a compatible model is trained.
  8. **AI Business Insights** — Works 100% deterministically without an LLM API key; supports optional LLM provider config.
  9. **Reports & Exports** — Downloadable PDF reports, cleaned CSV, model metrics, and chart PNG exports.
  10. **Settings & Project Info** — Runtime health, capabilities, and optional LLM configuration.
- **Responsive Enterprise UI**: Works across desktop (with collapsible sidebar), laptop, tablet, and mobile phones (accessible drawer, zero horizontal overflow, reduced-motion support).

---

## Local Development Setup

### Prerequisites
- Python **3.12+**
- Node.js **18+** & npm

### 1. Backend Startup (Port `8001`)
```powershell
cd backend
pip install -r requirements.txt
cd ..
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8001 --reload
```

### 2. Frontend Startup (Port `5173`)
```powershell
cd frontend
npm install
npm run dev
```
Open **http://localhost:5173**. The default Google Drive CSV loads automatically via the backend.

---

## Running Tests

### Backend (`pytest`)
```powershell
cd backend
python -m pytest -v
```

### Frontend (`tsc`, `vite build`, `vitest`)
```powershell
cd frontend
npm run build
npm test
```

---

## Deployment

See [`DEPLOYMENT_GUIDE.md`](DEPLOYMENT_GUIDE.md) and [`ENVIRONMENT_VARIABLES.md`](ENVIRONMENT_VARIABLES.md) for step-by-step instructions:
- **Frontend (`frontend/`)** → Vercel (`frontend/vercel.json` pre-configured with SPA fallback rewrites and security headers).
- **Backend (`backend/`)** → Persistent Python container host (`backend/Dockerfile`, `backend/Procfile`, `render.yaml`) with PostgreSQL recommended for production.

---

## Additional Reports
- [`PRODUCTION_READINESS_AUDIT.md`](PRODUCTION_READINESS_AUDIT.md)
- [`DATASET_ID_SYNC_BUGFIX_REPORT.md`](DATASET_ID_SYNC_BUGFIX_REPORT.md)
- [`FINAL_GOOGLE_DRIVE_INTEGRATION_AUDIT.md`](FINAL_GOOGLE_DRIVE_INTEGRATION_AUDIT.md)
- [`MOBILE_RESPONSIVENESS_REPORT.md`](MOBILE_RESPONSIVENESS_REPORT.md)
- [`PRODUCTION_TEST_REPORT.md`](PRODUCTION_TEST_REPORT.md)
- [`GITHUB_PUSH_REPORT.md`](GITHUB_PUSH_REPORT.md)
