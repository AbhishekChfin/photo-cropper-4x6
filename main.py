"""Barebones 4:6 portrait photo cropper & compressor powered by FastAPI + Pillow."""

from __future__ import annotations

import io
import re
from array import array
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

# Enable HEIC/HEIF (and related ISO BMFF) decoding inside Pillow.
register_heif_opener()

# Protect against decompression bombs while allowing legitimate 48-100 MP phone photos.
Image.MAX_IMAGE_PIXELS = 100_000_000

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

# Target 4:6 portrait aspect ratio (exact 2:3).
RATIO_W = 2
RATIO_H = 3
TARGET_RATIO = RATIO_W / RATIO_H

# Guard server memory against oversized uploads.
MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB
UPLOAD_CHUNK_BYTES = 1024 * 1024  # 1 MB chunks

# Strictly under 2 MB whether checked as decimal (2,000,000 B) or binary (2,097,152 B).
TARGET_MAX_BYTES = 1_950_000

# 1600x2400 px = 400 DPI at 4x6 in; sharp without unnecessary bloat.
MAX_OUT_SCALE = 800
MIN_OUT_SCALE = 60

ORIENTATION_LABELS = {
    1: "1 (Normal)",
    2: "2 (Flipped horizontal)",
    3: "3 (Rotated 180 deg)",
    4: "4 (Flipped vertical)",
    5: "5 (Transposed)",
    6: "6 (Rotated 90 deg CW - sideways)",
    7: "7 (Transverse)",
    8: "8 (Rotated 90 deg CCW - sideways)",
}

app = FastAPI(title="4:6 Photo Cropper")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def sanitize_base_name(filename: str | None) -> str:
    stem = Path(filename or "photo").stem
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", stem).strip("-")
    return cleaned or "photo"


async def read_upload_limited(upload: UploadFile, max_bytes: int) -> bytes:
    """Read an UploadFile in chunks and fail fast with HTTP 413 if too large."""
    chunks: list[bytes] = []
    total = 0
    while chunk := await upload.read(UPLOAD_CHUNK_BYTES):
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File is larger than {max_bytes // (1024 * 1024)} MB limit.",
            )
        chunks.append(chunk)

    if total == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    return b"".join(chunks)


def to_rgb(img: Image.Image) -> Image.Image:
    """Convert any image mode (alpha, palette, CMYK, 16-bit grayscale, etc.) to RGB."""
    has_alpha = img.mode in ("RGBA", "LA", "PA") or (
        img.mode == "P" and "transparency" in img.info
    )
    if has_alpha:
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background

    if img.mode in ("I;16", "I;16L", "I;16B", "I"):
        # Shift 16-bit samples (0..65535) down to 0..255 reliably across Pillow versions.
        gray_32 = img.convert("I")
        raw_vals = array("i", gray_32.tobytes())
        gray_8 = bytes(min(255, max(0, v >> 8)) for v in raw_vals)
        return Image.frombytes("L", gray_32.size, gray_8).convert("RGB")

    return img if img.mode == "RGB" else img.convert("RGB")


def crop_to_4x6(img: Image.Image, anchor: str) -> tuple[Image.Image, str]:
    """Crop an upright image to a 4:6 portrait aspect ratio using the chosen anchor."""
    w, h = img.size
    ratio = w / h

    if abs(ratio - TARGET_RATIO) < 0.002:
        return img, "none"

    if ratio > TARGET_RATIO:
        # Wider than 4:6 — crop horizontally.
        crop_w = min(w, round(h * TARGET_RATIO))
        slack = w - crop_w
        if anchor == "start":
            left = 0
        elif anchor == "end":
            left = slack
        else:
            left = slack // 2
        return img.crop((left, 0, left + crop_w, h)), "horizontal"

    # Taller than 4:6 — crop vertically.
    crop_h = min(h, round(w / TARGET_RATIO))
    slack = h - crop_h
    if anchor == "start":
        top = 0
    elif anchor == "end":
        top = slack
    else:
        top = slack // 2
    return img.crop((0, top, w, top + crop_h)), "vertical"


def encode_jpeg(img: Image.Image, quality: int) -> bytes:
    """Encode as JPEG without EXIF metadata so stale rotation tags can never linger."""
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True, progressive=True)
    return buf.getvalue()


def compress_under_limit(
    img: Image.Image, target_bytes: int = TARGET_MAX_BYTES
) -> tuple[bytes, int, tuple[int, int], bool]:
    """Binary-search JPEG quality for max fidelity under target_bytes; downscale if needed."""
    scale_k = max(1, min(MAX_OUT_SCALE, min(img.width // RATIO_W, img.height // RATIO_H)))
    initial_k = scale_k

    for _ in range(10):
        out_size = (scale_k * RATIO_W, scale_k * RATIO_H)
        candidate = (
            img if img.size == out_size else img.resize(out_size, Image.Resampling.LANCZOS)
        )

        # Fast path: high quality fits immediately.
        data = encode_jpeg(candidate, 92)
        if len(data) <= target_bytes:
            return data, 92, out_size, scale_k < initial_k

        # Binary search JPEG quality between 30 and 92.
        lo, hi = 30, 92
        best_data: bytes | None = None
        best_q = lo
        for _ in range(7):
            mid = (lo + hi) // 2
            trial = encode_jpeg(candidate, mid)
            if len(trial) <= target_bytes:
                best_data = trial
                best_q = mid
                lo = mid + 1
            else:
                hi = mid - 1

        if best_data is not None:
            return best_data, best_q, out_size, scale_k < initial_k

        # Extremely noisy image: step down exact 2:3 resolution and retry.
        if scale_k <= MIN_OUT_SCALE:
            return encode_jpeg(candidate, 30), 30, out_size, True
        scale_k = max(MIN_OUT_SCALE, int(scale_k * 0.85))

    raise RuntimeError("Could not compress image under 2 MB.")


def process_image_bytes(raw: bytes, anchor: str, rotate_deg: int) -> dict:
    """Decode any supported image, auto-orient, crop to 4:6, and compress under 2 MB."""
    with Image.open(io.BytesIO(raw)) as src:
        orig_format = src.format or "UNKNOWN"
        exif_orientation = src.getexif().get(0x0112)

        # Fix EXIF orientation once (for HEIC, pillow-heif applies irot during decode
        # and clears the orientation flag so exif_transpose won't double-rotate).
        oriented = ImageOps.exif_transpose(src)

        # Convert to RGB right away (also extracts frame 0 for animated GIF/WebP/APNG).
        rgb = to_rgb(oriented)
        orig_w, orig_h = rgb.size

    if rotate_deg in (90, 180, 270):
        # Pillow rotates counter-clockwise, so negate for intuitive clockwise steps.
        rgb = rgb.rotate(-rotate_deg, expand=True)

    cropped, crop_axis = crop_to_4x6(rgb, anchor)
    jpeg_bytes, quality, (out_w, out_h), downscaled = compress_under_limit(cropped)

    return {
        "bytes": jpeg_bytes,
        "orig_format": orig_format,
        "orig_dims": f"{orig_w} x {orig_h} px",
        "orig_bytes": len(raw),
        "exif_orientation": exif_orientation,
        "out_dims": f"{out_w} x {out_h} px",
        "out_bytes": len(jpeg_bytes),
        "out_quality": quality,
        "crop_axis": crop_axis,
        "downscaled": downscaled,
    }


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/process")
async def process_photo(
    file: UploadFile = File(...),
    anchor: str = Form("center"),
    rotate: int = Form(0),
) -> Response:
    if anchor not in ("start", "center", "end"):
        raise HTTPException(status_code=400, detail="anchor must be start, center, or end.")

    normalized_rotate = rotate % 360
    if normalized_rotate not in (0, 90, 180, 270):
        raise HTTPException(status_code=400, detail="rotate must be a multiple of 90.")

    raw = await read_upload_limited(file, MAX_UPLOAD_BYTES)

    try:
        # Run CPU-bound Pillow work in a thread pool so the event loop stays responsive.
        result = await run_in_threadpool(
            process_image_bytes, raw, anchor, normalized_rotate
        )
    except Image.DecompressionBombError as exc:
        raise HTTPException(
            status_code=413, detail="Image resolution is too large to process safely."
        ) from exc
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=400, detail="Could not read this file. Please upload a valid photo."
        ) from exc

    out_filename = f"{sanitize_base_name(file.filename)}-4x6.jpg"
    headers = {
        "Content-Disposition": f'attachment; filename="{out_filename}"',
        "X-Orig-Format": result["orig_format"],
        "X-Orig-Dims": result["orig_dims"],
        "X-Orig-Bytes": str(result["orig_bytes"]),
        "X-Out-Dims": result["out_dims"],
        "X-Out-Bytes": str(result["out_bytes"]),
        "X-Out-Quality": str(result["out_quality"]),
        "X-Out-Filename": out_filename,
        "X-Crop-Axis": result["crop_axis"],
        "X-Out-Downscaled": "true" if result["downscaled"] else "false",
    }
    exif_val = result["exif_orientation"]
    if isinstance(exif_val, int) and exif_val in ORIENTATION_LABELS:
        headers["X-Orig-Exif-Orientation"] = ORIENTATION_LABELS[exif_val]

    return Response(content=result["bytes"], media_type="image/jpeg", headers=headers)
