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
