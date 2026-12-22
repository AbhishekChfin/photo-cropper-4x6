"""End-to-end smoke tests for the running 4:6 Photo Cropper FastAPI server.

Usage (with uvicorn running on http://127.0.0.1:8000):
    python test_app.py
"""

from __future__ import annotations

import io
import os
import urllib.error
import urllib.request
from PIL import Image

BASE_URL = os.environ.get("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
TWO_MB_DECIMAL = 2_000_000
RATIO_W, RATIO_H = 2, 3


def post_multipart(
    url: str,
    file_bytes: bytes,
    filename: str,
    content_type: str = "application/octet-stream",
    fields: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    boundary = "----NiyoTestBoundary7MA4YWxkTrZu0gW"
    parts: list[bytes] = []

    for k, v in (fields or {}).items():
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{k}"\r\n\r\n'
            f"{v}\r\n".encode("utf-8")
        )

    parts.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n".encode("utf-8")
    )
    parts.append(file_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(parts)

    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            headers = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, headers, resp.read()
    except urllib.error.HTTPError as err:
        headers = {k.lower(): v for k, v in err.headers.items()}
        return err.code, headers, err.read()


def get(url: str) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


def assert_exact_4x6_jpeg(data: bytes, headers: dict[str, str]) -> Image.Image:
    assert len(data) < TWO_MB_DECIMAL, f"Expected < 2 MB, got {len(data)} bytes"
    img = Image.open(io.BytesIO(data))
    assert img.format == "JPEG", f"Expected JPEG, got {img.format}"
    w, h = img.size
    assert w < h, f"Expected portrait (w < h), got {w}x{h}"
    assert w * RATIO_H == h * RATIO_W, f"Not exact 2:3 ratio: {w}x{h}"
    assert img.getexif().get(0x0112) in (None, 1), "EXIF orientation should be stripped/1"
    assert headers.get("content-type", "").startswith("image/jpeg")
    return img


def make_wide_png() -> bytes:
    img = Image.new("RGB", (1800, 900))
    img.paste((220, 60, 60), (0, 0, 600, 900))
    img.paste((60, 180, 90), (600, 0, 1200, 900))
    img.paste((60, 100, 220), (1200, 0, 1800, 900))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_tall_png() -> bytes:
    img = Image.new("RGB", (900, 2000))
    img.paste((240, 140, 40), (0, 0, 900, 666))
    img.paste((30, 160, 160), (0, 666, 900, 1333))
    img.paste((130, 70, 180), (0, 1333, 900, 2000))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_rgba_transparent_png() -> bytes:
    img = Image.new("RGBA", (1000, 1500), (0, 0, 0, 0))
    # Draw small opaque red square in center; corners stay transparent
    img.paste((255, 0, 0, 255), (400, 650, 600, 850))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_sideways_exif6_jpeg() -> bytes:
    img = Image.new("RGB", (1800, 900), (60, 120, 200))
    exif = Image.Exif()
    exif[0x0112] = 6  # Rotate 90 CW (sideways)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90, exif=exif.tobytes())
    return buf.getvalue()


def make_big_noisy_jpeg() -> bytes:
    raw = os.urandom(2000 * 3000 * 3)
    img = Image.frombytes("RGB", (2000, 3000), raw)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=100)
    return buf.getvalue()


def make_16bit_gray_png() -> bytes:
    # Mid-gray 16-bit PNG (~32768 -> should map near 128, not clipped to 255 white)
    img = Image.new("I;16", (600, 900), 32768)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_cmyk_jpeg() -> bytes:
    img = Image.new("CMYK", (800, 1200), (100, 50, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def make_heic_if_supported() -> bytes | None:
    try:
        from pillow_heif import register_heif_opener

        register_heif_opener()
        img = Image.new("RGB", (1800, 900), (90, 160, 220))
        exif = Image.Exif()
        exif[0x0112] = 6  # sideways HEIC
        buf = io.BytesIO()
        img.save(buf, format="HEIF", quality=80, exif=exif.tobytes())
        return buf.getvalue()
    except Exception as exc:
        print(f"[SKIP] Could not generate local HEIC sample: {exc}")
        return None


def main() -> None:
    passed = 0

    def check(name: str, fn) -> None:
        nonlocal passed
        fn()
        passed += 1
        print(f"[PASS] {name}")

    # 1. Health & root HTML
    def t_health():
        code, body = get(f"{BASE_URL}/health")
        assert code == 200 and b"ok" in body, (code, body)
        code2, html = get(f"{BASE_URL}/")
        assert code2 == 200 and b"4:6 Photo Cropper" in html

    check("GET /health and GET /", t_health)

    # 2. Wide landscape PNG (center = green)
    def t_wide():
        code, h, data = post_multipart(
            f"{BASE_URL}/api/process", make_wide_png(), "wide.png", "image/png"
        )
        assert code == 200, (code, data)
        img = assert_exact_4x6_jpeg(data, h)
        assert h.get("x-crop-axis") == "horizontal"
        r, g, b = img.getpixel((img.width // 2, img.height // 2))
        assert g > r and g > b, f"Center crop should be green, got {(r, g, b)}"

    check("Wide PNG center-crops to green 4:6", t_wide)

    # 3. Wide PNG anchor=start (left = red) & anchor=end (right = blue)
    def t_wide_anchors():
        code, h, data = post_multipart(
            f"{BASE_URL}/api/process",
            make_wide_png(),
            "wide.png",
            "image/png",
            {"anchor": "start"},
        )
        assert code == 200
        img_l = assert_exact_4x6_jpeg(data, h)
        r, g, b = img_l.getpixel((img_l.width // 2, img_l.height // 2))
        assert r > g and r > b, f"Left anchor should be red, got {(r, g, b)}"

        code2, h2, data2 = post_multipart(
            f"{BASE_URL}/api/process",
            make_wide_png(),
            "wide.png",
            "image/png",
            {"anchor": "end"},
        )
        assert code2 == 200
        img_r = assert_exact_4x6_jpeg(data2, h2)
        r, g, b = img_r.getpixel((img_r.width // 2, img_r.height // 2))
        assert b > r and b > g, f"Right anchor should be blue, got {(r, g, b)}"

    check("Wide PNG anchors (start=red, end=blue)", t_wide_anchors)

    # 4. Tall portrait PNG (center = teal, top = orange)
    def t_tall():
        code, h, data = post_multipart(
            f"{BASE_URL}/api/process",
            make_tall_png(),
            "tall.png",
            "image/png",
            {"anchor": "center"},
        )
        assert code == 200
        img = assert_exact_4x6_jpeg(data, h)
        assert h.get("x-crop-axis") == "vertical"
        r, g, b = img.getpixel((img.width // 2, img.height // 2))
        assert g > r and b > r, f"Center should be teal, got {(r, g, b)}"

    check("Tall PNG vertical center crop", t_tall)

    # 5. Transparent RGBA PNG -> white background (not black!)
    def t_rgba():
        code, h, data = post_multipart(
            f"{BASE_URL}/api/process",
            make_rgba_transparent_png(),
            "alpha.png",
            "image/png",
        )
        assert code == 200
        img = assert_exact_4x6_jpeg(data, h)
        corner = img.getpixel((5, 5))
        assert all(c > 240 for c in corner), f"Expected white background, got {corner}"

    check("Transparent RGBA PNG composites onto white", t_rgba)

    # 6. Sideways JPEG (EXIF Orientation = 6) -> auto-oriented portrait
    def t_exif6():
        code, h, data = post_multipart(
            f"{BASE_URL}/api/process",
            make_sideways_exif6_jpeg(),
            "sideways.jpg",
            "image/jpeg",
        )
        assert code == 200, (code, data)
        img = assert_exact_4x6_jpeg(data, h)
        assert h.get("x-orig-dims") == "900 x 1800 px", h.get("x-orig-dims")
        assert h.get("x-orig-exif-orientation", "").startswith("6 "), h.get(
            "x-orig-exif-orientation"
        )
        assert img.size == (900, 1350), img.size

    check("Sideways EXIF-6 JPEG auto-orients cleanly (no header crash)", t_exif6)

    # 7. Manual Rotate 90 deg on sideways JPEG
    def t_rotate():
        code, h, data = post_multipart(
            f"{BASE_URL}/api/process",
            make_sideways_exif6_jpeg(),
            "sideways.jpg",
            "image/jpeg",
            {"rotate": "90"},
        )
        assert code == 200
        img = assert_exact_4x6_jpeg(data, h)
        assert h.get("x-crop-axis") == "horizontal"
        assert img.size == (600, 900), img.size

    check("Manual rotate=90 updates crop axis and dimensions", t_rotate)

    # 8. Large noisy JPEG (>2 MB) -> strictly under 2 MB
    def t_big():
        noisy = make_big_noisy_jpeg()
        assert len(noisy) > TWO_MB_DECIMAL, f"Expected test image > 2MB, got {len(noisy)}"
        code, h, data = post_multipart(
            f"{BASE_URL}/api/process", noisy, "big_noisy.jpg", "image/jpeg"
        )
        assert code == 200, (code, data)
        img = assert_exact_4x6_jpeg(data, h)
        print(
            f"       big_noisy: {len(noisy)/1e6:.2f} MB -> {len(data)/1e6:.2f} MB "
            f"({img.size[0]}x{img.size[1]}, q={h.get('x-out-quality')}%)"
        )

    check("Large noisy JPEG compresses strictly under 2 MB", t_big)

    # 9. 16-bit grayscale PNG
    def t_16bit():
        code, h, data = post_multipart(
            f"{BASE_URL}/api/process", make_16bit_gray_png(), "gray16.png", "image/png"
        )
        assert code == 200, (code, data)
        img = assert_exact_4x6_jpeg(data, h)
        px = img.getpixel((img.width // 2, img.height // 2))
        assert 100 <= px[0] <= 155, f"16-bit mid-gray should map near 128, got {px}"

    check("16-bit grayscale PNG scales accurately to RGB", t_16bit)

    # 10. CMYK JPEG
    def t_cmyk():
        code, h, data = post_multipart(
            f"{BASE_URL}/api/process", make_cmyk_jpeg(), "cmyk.jpg", "image/jpeg"
        )
        assert code == 200, (code, data)
        assert_exact_4x6_jpeg(data, h)

    check("CMYK JPEG converts cleanly to RGB", t_cmyk)

    # 11. Real sideways HEIC (if pillow-heif encoder is available locally)
    heic_bytes = make_heic_if_supported()
    if heic_bytes is not None:
        def t_heic():
            code, h, data = post_multipart(
                f"{BASE_URL}/api/process", heic_bytes, "IMG_0001.HEIC", "image/heic"
            )
            assert code == 200, (code, data)
            img = assert_exact_4x6_jpeg(data, h)
            assert h.get("x-orig-format") in ("HEIF", "HEIC"), h.get("x-orig-format")
            assert img.size == (900, 1350), img.size

        check("Real sideways HEIC decodes, orients, crops to 4:6", t_heic)

    # 12. Validation / error cases
    def t_errors():
        code, _, _ = post_multipart(
            f"{BASE_URL}/api/process", b"not an image", "fake.jpg", "image/jpeg"
        )
        assert code == 400, f"Expected 400 for invalid image, got {code}"

        code2, _, _ = post_multipart(
            f"{BASE_URL}/api/process", b"", "empty.jpg", "image/jpeg"
        )
        assert code2 == 400, f"Expected 400 for empty file, got {code2}"

        code3, _, _ = post_multipart(
            f"{BASE_URL}/api/process",
            make_wide_png(),
            "wide.png",
            "image/png",
            {"anchor": "bogus"},
        )
        assert code3 == 400, f"Expected 400 for bad anchor, got {code3}"

        code4, _, _ = post_multipart(
            f"{BASE_URL}/api/process",
            make_wide_png(),
            "wide.png",
            "image/png",
            {"rotate": "45"},
        )
        assert code4 == 400, f"Expected 400 for bad rotate, got {code4}"

    check("Error handling (invalid file, empty, bad anchor, bad rotate -> 400)", t_errors)

    print(f"\nALL {passed} TEST CASES PASSED!")


if __name__ == "__main__":
    main()
