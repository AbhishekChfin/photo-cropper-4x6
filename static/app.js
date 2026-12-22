(() => {
  "use strict";

  const dropzone = document.getElementById("dropzone");
  const fileInput = document.getElementById("file-input");
  const statusEl = document.getElementById("status");
  const errorEl = document.getElementById("error");
  const workspaceEl = document.getElementById("workspace");
  const originalPreview = document.getElementById("original-preview");
  const originalFallback = document.getElementById("original-fallback");
  const outputPreview = document.getElementById("output-preview");
  const originalMeta = document.getElementById("original-meta");
  const outputMeta = document.getElementById("output-meta");
  const downloadBtn = document.getElementById("download-btn");
  const rotateBtn = document.getElementById("rotate-btn");
  const resetBtn = document.getElementById("reset-btn");
  const anchorLabel = document.getElementById("anchor-label");
  const anchorChips = Array.from(document.querySelectorAll(".chip[data-anchor]"));

  let currentFile = null;
  let rotationDeg = 0;
  let anchor = "center";
  let originalUrl = null;
  let outputUrl = null;
  let requestId = 0;

  function showStatus(msg) {
    statusEl.textContent = msg;
    statusEl.classList.remove("hidden");
  }

  function hideStatus() {
    statusEl.classList.add("hidden");
    statusEl.textContent = "";
  }

  function showError(msg) {
    errorEl.textContent = msg;
    errorEl.classList.remove("hidden");
  }

  function hideError() {
    errorEl.classList.add("hidden");
    errorEl.textContent = "";
  }

  function revokeUrl(url) {
    if (url) URL.revokeObjectURL(url);
    return null;
  }

  function formatBytes(bytes) {
    const n = Number(bytes) || 0;
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  }

  function setMetaRows(dl, rows) {
    dl.innerHTML = "";
    for (const [label, value, extraClass] of rows) {
      const dt = document.createElement("dt");
      dt.textContent = label;
      const dd = document.createElement("dd");
      dd.textContent = value;
      if (extraClass) dd.className = extraClass;
      dl.append(dt, dd);
    }
  }

  function updateAnchorControls(axis) {
    const labels =
      axis === "horizontal"
        ? { start: "Left", center: "Center", end: "Right" }
        : { start: "Top", center: "Center", end: "Bottom" };
    anchorLabel.textContent = axis === "none" ? "Crop (already 4:6)" : "Crop";
    for (const chip of anchorChips) {
      chip.textContent = labels[chip.dataset.anchor];
      chip.disabled = axis === "none";
    }
  }

  async function processOnServer() {
    if (!currentFile) return;
    const myId = ++requestId;

    hideError();
    showStatus("Uploading and processing photo on server…");

    const formData = new FormData();
    formData.append("file", currentFile);
    formData.append("anchor", anchor);
    formData.append("rotate", String(rotationDeg));

    try {
      const res = await fetch("/api/process", { method: "POST", body: formData });
      if (myId !== requestId) return;

      if (!res.ok) {
        let message = "Failed to process image.";
        try {
          const data = await res.json();
          if (data && data.detail) message = data.detail;
        } catch {
          // Keep generic error message.
        }
        hideStatus();
        showError(message);
        return;
      }

      const blob = await res.blob();
      if (myId !== requestId) return;

      outputUrl = revokeUrl(outputUrl);
      outputUrl = URL.createObjectURL(blob);
      outputPreview.src = outputUrl;

      const filename = res.headers.get("X-Out-Filename") || "photo-4x6.jpg";
      downloadBtn.href = outputUrl;
      downloadBtn.download = filename;

      const origBytes = Number(res.headers.get("X-Orig-Bytes") || currentFile.size);
      const outBytes = Number(res.headers.get("X-Out-Bytes") || blob.size);
      const exif = res.headers.get("X-Orig-Exif-Orientation");
      const cropAxis = res.headers.get("X-Crop-Axis") || "none";
      const downscaled = res.headers.get("X-Out-Downscaled") === "true";

      updateAnchorControls(cropAxis);

      const origRows = [
        ["File", currentFile.name],
        ["Format", res.headers.get("X-Orig-Format") || currentFile.type || "Unknown"],
        ["Dimensions", res.headers.get("X-Orig-Dims") || "—"],
        ["Size", formatBytes(origBytes)],
      ];
      if (exif) origRows.push(["EXIF orient.", exif]);
      setMetaRows(originalMeta, origRows);

      const underLimit = outBytes < 2_000_000;
      const outRows = [
        ["File", filename],
        ["Dimensions", res.headers.get("X-Out-Dims") || "—"],
        ["Aspect ratio", "4:6 portrait (exact 2:3)"],
        ["Size", underLimit ? `${formatBytes(outBytes)} (< 2 MB ✓)` : formatBytes(outBytes), underLimit ? "ok" : ""],
        ["JPEG quality", `${res.headers.get("X-Out-Quality") || "—"}%`],
      ];
      if (origBytes > outBytes && origBytes > 0) {
        outRows.push(["Saved", `${Math.round((1 - outBytes / origBytes) * 100)}% smaller`]);
      }
      if (downscaled) {
        outRows.push(["Note", "Downscaled to stay under 2 MB"]);
      }
      setMetaRows(outputMeta, outRows);

      workspaceEl.classList.remove("hidden");
      hideStatus();
    } catch {
      if (myId !== requestId) return;
      hideStatus();
      showError("Could not reach the server. Please try again.");
    }
  }

  function handleFile(file) {
    if (!file) return;
    currentFile = file;
    rotationDeg = 0;
    anchor = "center";
    for (const chip of anchorChips) {
      chip.classList.toggle("active", chip.dataset.anchor === "center");
    }

    originalUrl = revokeUrl(originalUrl);
    originalUrl = URL.createObjectURL(file);
    originalFallback.classList.add("hidden");
    originalPreview.classList.remove("hidden");
    originalPreview.src = originalUrl;

    processOnServer();
  }

  // Some browsers cannot render raw HEIC/TIFF in <img>, even though FastAPI decodes it.
  originalPreview.addEventListener("error", () => {
    originalPreview.classList.add("hidden");
    originalFallback.classList.remove("hidden");
  });

  function resetAll() {
    requestId++;
    currentFile = null;
    originalUrl = revokeUrl(originalUrl);
    outputUrl = revokeUrl(outputUrl);
    fileInput.value = "";
    originalPreview.removeAttribute("src");
    outputPreview.removeAttribute("src");
    workspaceEl.classList.add("hidden");
    hideStatus();
    hideError();
    dropzone.focus();
  }

  dropzone.addEventListener("click", () => fileInput.click());
  dropzone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fileInput.click();
    }
  });

  fileInput.addEventListener("change", () => {
    const file = fileInput.files && fileInput.files[0];
    if (file) handleFile(file);
  });

  for (const evtName of ["dragenter", "dragover"]) {
    dropzone.addEventListener(evtName, (e) => {
      e.preventDefault();
      dropzone.classList.add("dragover");
    });
  }

  for (const evtName of ["dragleave", "drop"]) {
    dropzone.addEventListener(evtName, (e) => {
      e.preventDefault();
      dropzone.classList.remove("dragover");
    });
  }

  dropzone.addEventListener("drop", (e) => {
    const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (file) handleFile(file);
  });

  rotateBtn.addEventListener("click", () => {
    if (!currentFile) return;
    rotationDeg = (rotationDeg + 90) % 360;
    processOnServer();
  });

  resetBtn.addEventListener("click", resetAll);

  for (const chip of anchorChips) {
    chip.addEventListener("click", () => {
      const next = chip.dataset.anchor;
      if (!next || next === anchor) return;
      anchor = next;
      for (const c of anchorChips) {
        c.classList.toggle("active", c === chip);
      }
      if (currentFile) processOnServer();
    });
  }
})();
