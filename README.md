# 4:6 Photo Cropper (FastAPI + Pillow)

Barebones web app that accepts any photo format (JPEG, PNG, WebP, GIF, BMP, TIFF, AVIF, HEIC/HEIF), auto-orients sideways photos, crops to an exact 4:6 portrait aspect ratio, compresses strictly under 2 MB, and lets the user download it.

## Project structure

- `main.py` — FastAPI backend (`GET /`, `GET /health`, `POST /api/process`) using `Pillow` + `pillow-heif`.
- `static/index.html`, `static/styles.css`, `static/app.js` — Minimal frontend that posts the uploaded photo to `/api/process` and renders the preview + download button.
- `requirements.txt` — Python dependencies.
- `Dockerfile` / `render.yaml` — Ready-to-deploy configs.

## Run locally

```bash
cd /Users/banti/Documents/Assignments/niyo
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

Open http://127.0.0.1:8000/.

*(Optional: you can delete the old root-level `index.html`, `styles.css`, and `app.js` files from the earlier JS-only version.)*

## Deploy (pick one)

- **Render (easiest free tier):** Push this folder to GitHub → **New → Blueprint** on Render → it picks up `render.yaml` automatically.
- **Railway:** Push to GitHub → **New Project → Deploy from GitHub** → auto-detects `Dockerfile`.

## Interview walkthrough (10 MB sideways HEIC upload)

1. **Chunked upload limit:** `read_upload_limited()` reads in 1 MB chunks and stops immediately with HTTP `413` past 25 MB, plus `Image.MAX_IMAGE_PIXELS` protects against decompression bombs.
2. **Server-side format support:** `register_heif_opener()` adds native `libheif` decoding to Pillow, so HEIC/HEIF and every standard image format use the exact same `Image.open()` path regardless of browser.
3. **Orientation fix (no double rotation):** Reads EXIF tag `0x0112` for diagnostics and calls `ImageOps.exif_transpose()` once (`pillow-heif` applies HEIC `irot` during decode and clears the tag). Re-encoding without EXIF strips stale metadata so the output is always upright.
4. **Safe conversion & crop:** Composites transparency onto white, handles 16-bit grayscale / CMYK / palette modes, crops to an exact integer `2:3` ratio (capped at `1600×2400` px with Lanczos resampling).
5. **Deterministic <2 MB compression:** Targets `1.95 MB` (safe for both 2 MB decimal and 2 MiB binary), binary-searching JPEG quality `30–92`, stepping down resolution only if needed.
6. **Non-blocking & stateless:** Heavy Pillow work runs inside `run_in_threadpool` so FastAPI's event loop stays responsive; images are processed in memory and returned directly (nothing saved to disk).
