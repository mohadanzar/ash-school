# Deploy School ERP on Netlify (frontend) + Render (backend)

Netlify is ideal for the **React static site**. The **FastAPI API and PostgreSQL** must run on a service that supports long-lived processes and a database (we use [Render](https://render.com) via `render.yaml` in the repo root).

After both are live, the browser talks to your Netlify URL; API traffic is proxied to Render so you do not need cross-origin cookies in production.

## 1. Deploy the API on Render

1. Push this repo to GitHub (or GitLab).
2. In Render: **New → Blueprint** and select the repo (`render.yaml` is detected).
3. When prompted, set:
   - **`FRONTEND_URL`** — your Netlify site URL, e.g. `https://your-app.netlify.app` (you can update after Netlify is created).
   - **`CORS_ORIGINS`** — same URL (comma-separated if you have a custom domain too), e.g. `https://your-app.netlify.app,https://www.yourschool.org`
4. Wait for deploy; note the API URL, e.g. `https://school-erp-api.onrender.com`.
5. Open `https://school-erp-api.onrender.com/health` — should return OK.
6. Demo login (if `SEED_DEMO=true`): admin from seed output / `seed-demo` CLI docs in README.

**Note:** Free Render web services sleep after inactivity; the first request after idle can take ~30–60s.

## 2. Deploy the frontend on Netlify

1. **Add new site → Import from Git** and select this repo.
2. Netlify reads root **`netlify.toml`** (builds `frontend/`, publishes `frontend/dist`). Do **not** set the Netlify UI “Base directory” to `frontend` only — leave it empty so the repo-root `netlify.toml` and `netlify/edge-functions` are used.
3. Set **environment variables** (Site settings → Environment variables):

   | Variable | Value | Required |
   |----------|--------|----------|
   | `NETLIFY_API_ORIGIN` | `https://school-erp-api.onrender.com` (no trailing slash) | **Required** — Edge proxy + build redirects send `/api` and `/files` here |
   | `VITE_API_ORIGIN` | Leave **unset** when using the proxy | Optional — only if you call the API directly (requires CORS) |

   For **ash-school.netlify.app**, use your real Render API URL and set on the API:
   `CORS_ORIGINS=https://ash-school.netlify.app` and `FRONTEND_URL=https://ash-school.netlify.app`.

4. **Deploy site** (clear build cache if an older deploy had no API URL).
5. Copy the Netlify URL (e.g. `https://your-app.netlify.app`) back to Render:
   - Update **`FRONTEND_URL`** and **`CORS_ORIGINS`** on the API service.
   - Redeploy the API if you changed env vars.

## 3. Verify

1. Open your Netlify URL — login page should load school branding from `/api/v1/school/branding` (proxied).
2. Sign in with demo credentials.
3. Admin → Settings → Portal themes — save should work (PUT proxied to Render).

## How it works

- **`npm run build:netlify`** builds the SPA and writes `dist/_redirects`:
  - `/api/*` → `{NETLIFY_API_ORIGIN}/api/*`
  - `/files/*` → `{NETLIFY_API_ORIGIN}/files/*`
  - `/*` → `index.html` (SPA)
- The app uses relative `/api/v1` when `VITE_API_ORIGIN` is empty, so all XHR goes through Netlify’s proxy.

## Alternative: direct API URL (no Netlify proxy)

Set **`VITE_API_ORIGIN`** to your Render URL at **build time** on Netlify. Do **not** set `NETLIFY_API_ORIGIN`. Ensure **`CORS_ORIGINS`** on the API includes your Netlify (and custom) origins.

## Local development (unchanged)

- Backend: `.\start-backend.ps1` → port **8001**
- Frontend: `cd frontend && npm run dev` — Vite proxies `/api` to `VITE_API_TARGET` in `.env.development`

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| Login fails / network error | Check `NETLIFY_API_ORIGIN`, Redeploy frontend; confirm API `/health` |
| 502 on `/api/*` | Render service cold start or crashed — check Render logs |
| CORS errors | Use proxy (`NETLIFY_API_ORIGIN`) or add Netlify URL to `CORS_ORIGINS` |
| Themes 404 | Old API build — redeploy Render from latest `main` |