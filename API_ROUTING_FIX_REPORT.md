# API Routing Fix Report

**Date:** 2026-12-27

## Problem
On `https://flipkart-machine-learning-project.vercel.app`, all `/api/*` endpoints returned `200 text/html` (`index.html`) because `frontend/vercel.json` had:
```json
{ "source": "/((?!assets/).*)", "destination": "/index.html" }
```
and Vercel had `rootDirectory: "frontend"` with no `VITE_API_BASE_URL` configured.

## Changes Made
1. **`frontend/vercel.json`**: Updated SPA fallback rewrite to exclude `/api/`:
   ```json
   { "source": "/((?!api/|assets/).*)", "destination": "/index.html" }
   ```
   Nested frontend routes (`/eda`, `/intelligence`, `/ml-lab`, `/prediction`, etc.) still resolve cleanly to `/index.html`, while `/api/*` is never intercepted as HTML.
2. **`frontend/src/api/client.ts`**: Added explicit HTML-response detection (`contentType.includes('text/html')`) for both error and `200 OK` responses, throwing a structured `ApiError` with HTTP `502` explaining that the backend is not routed behind `/api/*` (or `VITE_API_BASE_URL` is missing).
3. **`backend/app/routers/health.py`**: Upgraded `GET /api/health` to verify real DB connectivity (`SELECT 1`) and return HTTP `503` if disconnected.

## Verification
- Frontend `tsc && vite build`: **PASSED** (`13.64s`, zero errors, zero chunk warnings).
- Local FastAPI backend (`http://127.0.0.1:8001`): `GET /api/health`, `GET /api/datasets/active`, and `GET /api/analytics/overview` all return real JSON in `< 30 ms`.
- Live Vercel deployment currently still awaits deploying the FastAPI backend host (Render/Railway) and setting `VITE_API_BASE_URL` in Vercel environment variables.
