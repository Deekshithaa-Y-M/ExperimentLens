# Deployment Guide (Beginner-Friendly)

This app has two parts:
1. **The website (frontend)**: `index.html`, `experimentlens.css`, `experimentlens.js` (static files you can host free on **GitHub Pages**).
2. **The brain (Python API backend)**: FastAPI inside `backend/`, packaged with `Dockerfile` (you can host it on **Render** using the included `render.yaml`).

GitHub Pages alone cannot run Python — that's why both parts must be hosted and linked together.

## Step 1: Deploy the Python API on Render

1. Push your latest code to GitHub.
2. Go to <https://render.com>, sign in with GitHub, and click **New → Blueprint**.
3. Select this repository — Render automatically detects `render.yaml` and `Dockerfile`.
4. Fill in the environment variables Render asks for:
   - `EXPERIMENTLENS_ALLOWED_HOSTS`: your Render hostname (for example `nijamiq-api.onrender.com`, no `https://`).
   - `EXPERIMENTLENS_CORS_ALLOWED_ORIGINS`: your GitHub Pages website URL (for example `https://your-username.github.io`, no trailing slash).
   - `EXPERIMENTLENS_API_KEY` *(optional)*: **leave blank for a public demo**, or set a secret string to lock `/api/v1/*` behind an API key.
5. Click **Apply** and wait for the build to finish.
6. Verify it works by opening `https://your-app.onrender.com/health` in your browser — you should see `{"status":"ok"}`.

> **Note about SQLite storage on free tier**: Render's free tier uses temporary disk (`/tmp/experimentlens.db`), so saved history resets when the server restarts. Attach a persistent disk (or switch to Postgres later) if you need permanent history across restarts.

## Step 2: Host the Website on GitHub Pages

1. In `index.html`, optionally add `data-api-base="https://your-app.onrender.com"` to the `<html>` tag so visitors don't have to type the API address manually.
2. Push to GitHub.
3. On GitHub, go to **Settings → Pages** and select **Deploy from a branch** → `main` → `/ (root)` (or publish `dist/` via GitHub Actions).
4. Open your GitHub Pages URL and run a test analysis!
