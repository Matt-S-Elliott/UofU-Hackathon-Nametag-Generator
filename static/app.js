const state = {
  rows: [],
  selectedRowIndex: null,
  imageCache: new Map(),
  runtimeWarnings: new Map(),
  preview: {
    key: null,
    data: null,
    pending: false,
    requestId: 0,
    error: null,
  },
};

const presets = {
  "midnight-copper": { base: "#1f3137", accent: "#c77437", detail: "#e9dbc4", line: "#d07d4d" },
  "marine-ice": { base: "#16535a", accent: "#eef5f7", detail: "#6bb7c1", line: "#c5e3e8" },
  "forest-cream": { base: "#284738", accent: "#f4ebd4", detail: "#88b486", line: "#d3bf97" },
  "charcoal-signal": { base: "#272a31", accent: "#e5e4df", detail: "#d35c42", line: "#ffd06a" },
};

const els = {
  csvDisplay: document.getElementById("csvDisplay"),
  csvFileInput: document.getElementById("csvFileInput"),
  loadCsvButton: document.getElementById("loadCsvButton"),
  importStatus: document.getElementById("importStatus"),
  rowTableBody: document.getElementById("rowTableBody"),
  previewCanvas: document.getElementById("previewCanvas"),
  previewTitle: document.getElementById("previewTitle"),
  previewMessages: document.getElementById("previewMessages"),
  exportButton: document.getElementById("exportButton"),
};

const controlIds = [
  "tagWidth",
  "tagHeight",
  "cornerRadius",
  "baseThickness",
  "reliefHeight",
  "margin",
  "nameHeight",
  "titleHeight",
  "imageBox",
  "plateSpacing",
  "bedWidth",
  "exportColumns",
  "exportRows",
  "magnetRecessEnabled",
  "magnetRecessWidth",
  "magnetRecessHeight",
  "magnetRecessDepth",
  "fontName",
  "styleMode",
  "colorPreset",
];

for (const id of controlIds) {
  document.getElementById(id).addEventListener("input", () => {
    refreshRuntimeWarnings();
    renderTable();
    renderPreview();
  });
}

els.loadCsvButton.addEventListener("click", () => els.csvFileInput.click());
els.csvFileInput.addEventListener("change", loadFolderFromPicker);
els.exportButton.addEventListener("click", exportPlate);

async function readJsonResponse(response, fallbackMessage) {
  const rawText = await response.text();
  try {
    return JSON.parse(rawText);
  } catch (error) {
    if (response.url.includes("/api/preview")) {
      throw new Error("Preview API unavailable. Restart `python3 server.py` and refresh the page.");
    }
    throw new Error(fallbackMessage);
  }
}

async function loadFolderFromPicker(event) {
  const files = Array.from(event.target.files || []);
  if (!files.length) {
    return;
  }

  const csvFiles = files.filter((file) => file.name.toLowerCase().endsWith(".csv"));
  if (csvFiles.length !== 1) {
    const message = csvFiles.length === 0
      ? "The selected folder must contain exactly one .csv file."
      : `The selected folder contains ${csvFiles.length} CSV files. Please keep only one .csv in the folder.`;
    els.csvDisplay.value = "";
    setStatus(message, true);
    return;
  }

  const folderName = getFolderName(files);
  els.csvDisplay.value = folderName;
  setStatus(`Loading ${folderName}…`);
  try {
    const folderPayload = await Promise.all(files.map(async (file) => ({
      relative_path: file.webkitRelativePath || file.name,
      content_base64: await fileToBase64(file),
    })));
    const response = await fetch("/api/load_csv", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ folder_files: folderPayload }),
    });
    const data = await readJsonResponse(response, "Failed to load folder.");
    if (!response.ok) {
      throw new Error(data.error || "Failed to load folder.");
    }
    state.rows = data.rows || [];
    state.selectedRowIndex = state.rows.length ? 0 : null;
    state.runtimeWarnings.clear();
    resetPreviewState();
    refreshRuntimeWarnings();
    renderTable();
    renderPreview();
    const validCount = state.rows.filter((row) => !row.errors.length).length;
    setStatus(`Loaded ${state.rows.length} rows from ${data.csv_path} in ${folderName}. ${validCount} rows are currently exportable.`);
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    event.target.value = "";
  }
}

function getFolderName(files) {
  const relativePath = files[0]?.webkitRelativePath || "";
  const parts = relativePath.split("/").filter(Boolean);
  return parts.length > 1 ? parts[0] : "Selected folder";
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      const commaIndex = result.indexOf(",");
      resolve(commaIndex >= 0 ? result.slice(commaIndex + 1) : result);
    };
    reader.onerror = () => reject(new Error(`Failed to read ${file.name}.`));
    reader.readAsDataURL(file);
  });
}

function setStatus(message, isError = false) {
  els.importStatus.textContent = message;
  els.importStatus.style.color = isError ? "#8f431f" : "";
}

function getSettings() {
  return {
    tag_width_mm: numberValue("tagWidth"),
    tag_height_mm: numberValue("tagHeight"),
    corner_radius_mm: numberValue("cornerRadius"),
    base_thickness_mm: numberValue("baseThickness"),
    relief_height_mm: numberValue("reliefHeight"),
    margin_mm: numberValue("margin"),
    name_height_mm: numberValue("nameHeight"),
    title_height_mm: numberValue("titleHeight"),
    image_box_mm: numberValue("imageBox"),
    plate_spacing_mm: numberValue("plateSpacing"),
    bed_width_mm: numberValue("bedWidth"),
    export_columns: Math.max(0, Math.round(numberValue("exportColumns"))),
    export_rows: Math.max(0, Math.round(numberValue("exportRows"))),
    voxel_xy_mm: 0.5,
    layer_height_mm: 0.2,
    style: document.getElementById("styleMode").value,
    color_preset: document.getElementById("colorPreset").value,
    font_name: document.getElementById("fontName").value,
    magnet_recess_enabled: document.getElementById("magnetRecessEnabled").checked,
    magnet_recess_width_mm: numberValue("magnetRecessWidth"),
    magnet_recess_height_mm: numberValue("magnetRecessHeight"),
    magnet_recess_depth_mm: numberValue("magnetRecessDepth"),
  };
}

function numberValue(id) {
  return Number(document.getElementById(id).value);
}

function refreshRuntimeWarnings() {
  state.runtimeWarnings.clear();
  const settings = getSettings();
  for (const row of state.rows) {
    const warnings = computeRuntimeWarnings(row, settings);
    if (warnings.length) {
      state.runtimeWarnings.set(row.index, warnings);
    }
  }
  updateExportState();
}

function computeRuntimeWarnings(row, settings) {
  const warnings = [];
  if (!row.name) {
    warnings.push("Name is required.");
    return warnings;
  }
  const layout = computeLayout(row, settings);
  if (layout.nameScale < 0.5) {
    warnings.push("Name overflows the available area.");
  }
  if (row.title && layout.titleScale < 0.5) {
    warnings.push("Title overflows the available area.");
  }
  if (settings.magnet_recess_enabled) {
    if (settings.magnet_recess_depth_mm >= settings.base_thickness_mm - 0.39) {
      warnings.push("Magnet recess depth is too large for the current base thickness.");
    }
    const inset = 0.2;
    const maxRecessWidth = settings.tag_width_mm - (2 * inset);
    const maxRecessHeight = settings.tag_height_mm - (2 * inset);
    if (
      settings.magnet_recess_width_mm <= 0 ||
      settings.magnet_recess_height_mm <= 0 ||
      settings.magnet_recess_width_mm > maxRecessWidth ||
      settings.magnet_recess_height_mm > maxRecessHeight
    ) {
      warnings.push("Magnet recess dimensions do not fit within the tag.");
    }
  }
  if ((settings.export_columns > 0 && settings.export_rows === 0) || (settings.export_rows > 0 && settings.export_columns === 0)) {
    warnings.push("Set both export columns and export rows to enable multi-file grid export.");
  }
  return warnings;
}

function updateExportState() {
  const validRows = collectExportRows();
  els.exportButton.disabled = validRows.length === 0;
}

function renderTable() {
  const rows = state.rows;
  if (!rows.length) {
    els.rowTableBody.innerHTML = `<tr><td colspan="5" class="empty-state">No folder loaded yet.</td></tr>`;
    updateExportState();
    return;
  }

  const html = rows.map((row, idx) => {
    const runtimeWarnings = state.runtimeWarnings.get(row.index) || [];
    const issues = [...row.errors, ...runtimeWarnings];
    const statusClass = issues.length ? "status-warn" : "status-ok";
    const statusText = issues.length ? `${issues.length} issue${issues.length === 1 ? "" : "s"}` : "Ready";
    const selectedClass = idx === state.selectedRowIndex ? "is-selected" : "";
    const imageLabel = row.image_path ? row.image_path : "—";
    return `
      <tr class="${selectedClass}" data-row-idx="${idx}">
        <td>${idx + 1}</td>
        <td>${escapeHtml(row.name)}</td>
        <td>${escapeHtml(row.title || "—")}</td>
        <td>${escapeHtml(imageLabel)}</td>
        <td><span class="status-pill ${statusClass}">${statusText}</span></td>
      </tr>
    `;
  }).join("");

  els.rowTableBody.innerHTML = html;
  for (const rowEl of els.rowTableBody.querySelectorAll("tr[data-row-idx]")) {
    rowEl.addEventListener("click", () => {
      state.selectedRowIndex = Number(rowEl.dataset.rowIdx);
      resetPreviewState();
      renderTable();
      renderPreview();
    });
  }
  updateExportState();
}

function renderPreview() {
  const canvas = els.previewCanvas;
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "#f7f2ea";
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  const row = state.rows[state.selectedRowIndex];
  if (!row) {
    els.previewTitle.textContent = "Select a row to preview.";
    els.previewMessages.innerHTML = "";
    return;
  }
  const settings = getSettings();
  const exportTag = buildExportTag(row, settings);
  const previewKey = JSON.stringify({ settings, tag: exportTag });
  els.previewTitle.textContent = `${row.name}${row.title ? ` · ${row.title}` : ""}`;
  if (state.preview.key !== previewKey) {
    requestPreview(previewKey, settings, exportTag);
  }

  if (state.preview.data && state.preview.key === previewKey) {
    drawTagPreview(ctx, state.preview.data, settings);
  } else {
    drawPreviewLoading(ctx, settings);
  }

  const messages = [...row.errors, ...(state.runtimeWarnings.get(row.index) || [])];
  if (state.preview.error && state.preview.key === previewKey) {
    messages.unshift(state.preview.error);
  }
  if (!messages.length) {
    messages.push("This row is ready for export.");
  }
  els.previewMessages.innerHTML = messages
    .map((message) => `<div class="message-chip">${escapeHtml(message)}</div>`)
    .join("");
}

function resetPreviewState() {
  state.preview = {
    key: null,
    data: null,
    pending: false,
    requestId: state.preview.requestId + 1,
    error: null,
  };
}

function computeLayout(row, settings) {
  const width = settings.tag_width_mm;
  const height = settings.tag_height_mm;
  const margin = settings.margin_mm;
  const imageSize = row.image_url ? settings.image_box_mm : 0;
  const gutter = row.image_url ? Math.max(2, margin * 0.75) : 0;
  const textX = margin + imageSize + gutter;
  const textWidth = width - textX - margin;
  const topBand = height - margin * 2;
  const nameBoxHeight = Math.min(settings.name_height_mm + 4, topBand * 0.58);
  const titleGap = row.title ? Math.max(1.4, margin * 0.45) : 0;
  const titleBoxHeight = Math.max(0, topBand - nameBoxHeight - titleGap);

  const nameFit = measureTextFit(row.name, textWidth, nameBoxHeight, settings.name_height_mm);
  const titleFit = measureTextFit(row.title, textWidth, titleBoxHeight, settings.title_height_mm);

  return {
    width,
    height,
    margin,
    imageBox: row.image_url ? {
      x: margin,
      y: (height - imageSize) / 2,
      width: imageSize,
      height: imageSize,
    } : null,
    nameBox: {
      x: textX,
      y: margin,
      width: textWidth,
      height: nameBoxHeight,
    },
    titleBox: {
      x: textX,
      y: margin + nameBoxHeight + titleGap,
      width: textWidth,
      height: titleBoxHeight,
    },
    nameScale: nameFit.scale,
    nameFontPx: nameFit.fontPx,
    titleScale: titleFit.scale,
    titleFontPx: titleFit.fontPx,
  };
}

function measureTextFit(text, maxWidthMm, maxHeightMm, targetHeightMm) {
  if (!text || maxWidthMm <= 0 || maxHeightMm <= 0) {
    return { scale: 1, fontPx: 0 };
  }

  const tester = document.createElement("canvas").getContext("2d");
  const pxPerMm = 5;
  const startPx = Math.max(8, Math.min(targetHeightMm, maxHeightMm) * pxPerMm);
  let fontPx = startPx;
  const minPx = 6;
  const maxWidthPx = maxWidthMm * pxPerMm;
  const maxHeightPx = maxHeightMm * pxPerMm;

  while (fontPx >= minPx) {
    tester.font = `700 ${fontPx}px ${previewFontFamily()}`;
    const metrics = tester.measureText(text);
    const widthOk = metrics.width <= maxWidthPx;
    const height = (metrics.actualBoundingBoxAscent || fontPx * 0.7) + (metrics.actualBoundingBoxDescent || fontPx * 0.25);
    const heightOk = height <= maxHeightPx;
    if (widthOk && heightOk) {
      return { scale: fontPx / startPx, fontPx };
    }
    fontPx -= 1;
  }

  return { scale: minPx / startPx, fontPx: minPx };
}

function previewFontFamily() {
  const value = document.getElementById("fontName").value;
  if (value === "georgia-bold") {
    return '"Georgia", "Times New Roman", serif';
  }
  if (value === "courier-new-bold") {
    return '"Courier New", monospace';
  }
  if (value === "arial-bold") {
    return '"Arial", sans-serif';
  }
  return '"Verdana", "Arial", sans-serif';
}

async function requestPreview(previewKey, settings, tag) {
  const requestId = state.preview.requestId + 1;
  state.preview = {
    key: previewKey,
    data: null,
    pending: true,
    requestId,
    error: null,
  };

  try {
    const response = await fetch("/api/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ settings, tag }),
    });
    const data = await readJsonResponse(response, "Failed to build preview.");
    if (!response.ok) {
      throw new Error(data.error || "Failed to build preview.");
    }
    if (state.preview.requestId !== requestId) {
      return;
    }
    state.preview = {
      key: previewKey,
      data,
      pending: false,
      requestId,
      error: null,
    };
    renderPreview();
  } catch (error) {
    if (state.preview.requestId !== requestId) {
      return;
    }
    state.preview = {
      key: previewKey,
      data: null,
      pending: false,
      requestId,
      error: error.message,
    };
    renderPreview();
  }
}

function drawTagPreview(ctx, previewData, settings) {
  const palette = presets[settings.color_preset];
  const pad = 28;
  const scale = Math.min(
    (ctx.canvas.width - pad * 2) / previewData.width_mm,
    (ctx.canvas.height - pad * 2) / previewData.height_mm
  );
  const offsetX = (ctx.canvas.width - previewData.width_mm * scale) / 2;
  const offsetY = (ctx.canvas.height - previewData.height_mm * scale) / 2;

  ctx.save();
  ctx.translate(offsetX, offsetY);
  ctx.scale(scale, scale);
  ctx.translate(0, previewData.height_mm);
  ctx.scale(1, -1);
  drawFilledGeometry(ctx, previewData.base, palette.base);
  drawFilledGeometry(
    ctx,
    previewData.name,
    settings.style === "engraved" ? palette.detail : palette.accent
  );
  drawFilledGeometry(
    ctx,
    previewData.title,
    settings.style === "engraved" ? palette.accent : palette.detail
  );
  drawFilledGeometry(ctx, previewData.image, palette.line);
  drawGeometryStroke(ctx, previewData.base, palette.line, 0.5);
  drawGeometryStroke(ctx, previewData.recess, "rgba(20, 34, 36, 0.75)", 0.35, [1.4, 0.9]);

  ctx.restore();
}

function drawPreviewLoading(ctx, settings) {
  const palette = presets[settings.color_preset];
  const width = settings.tag_width_mm;
  const height = settings.tag_height_mm;
  const pad = 28;
  const scale = Math.min(
    (ctx.canvas.width - pad * 2) / width,
    (ctx.canvas.height - pad * 2) / height
  );
  const offsetX = (ctx.canvas.width - width * scale) / 2;
  const offsetY = (ctx.canvas.height - height * scale) / 2;

  ctx.save();
  ctx.translate(offsetX, offsetY);
  ctx.scale(scale, scale);
  roundRectPath(ctx, 0, 0, width, height, settings.corner_radius_mm);
  ctx.fillStyle = palette.base;
  ctx.globalAlpha = 0.55;
  ctx.fill();
  ctx.restore();
}

function drawFilledGeometry(ctx, polygons, fillStyle) {
  if (!polygons || !polygons.length) {
    return;
  }
  ctx.save();
  ctx.fillStyle = fillStyle;
  for (const polygon of polygons) {
    if (!polygon.length) {
      continue;
    }
    ctx.beginPath();
    polygon.forEach(([x, y], index) => {
      if (index === 0) {
        ctx.moveTo(x, y);
      } else {
        ctx.lineTo(x, y);
      }
    });
    ctx.closePath();
    ctx.fill();
  }
  ctx.restore();
}

function drawGeometryStroke(ctx, polygons, strokeStyle, lineWidth, dash = []) {
  if (!polygons || !polygons.length) {
    return;
  }
  ctx.save();
  ctx.strokeStyle = strokeStyle;
  ctx.lineWidth = lineWidth;
  ctx.setLineDash(dash);
  for (const polygon of polygons) {
    if (!polygon.length) {
      continue;
    }
    ctx.beginPath();
    polygon.forEach(([x, y], index) => {
      if (index === 0) {
        ctx.moveTo(x, y);
      } else {
        ctx.lineTo(x, y);
      }
    });
    ctx.closePath();
    ctx.stroke();
  }
  ctx.restore();
}

function roundRectPath(ctx, x, y, width, height, radius) {
  const r = Math.min(radius, width / 2, height / 2);
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + width, y, x + width, y + height, r);
  ctx.arcTo(x + width, y + height, x, y + height, r);
  ctx.arcTo(x, y + height, x, y, r);
  ctx.arcTo(x, y, x + width, y, r);
  ctx.closePath();
}

function collectExportRows() {
  const settings = getSettings();
  return state.rows.filter((row) => row.errors.length === 0 && (state.runtimeWarnings.get(row.index) || []).length === 0)
    .map((row) => buildExportTag(row, settings))
    .filter(Boolean);
}

function buildExportTag(row, settings) {
  const layout = computeLayout(row, settings);
  return {
    label: row.name,
    name: row.name,
    title: row.title || "",
    resolved_image_path: row.resolved_image_path || null,
    name_box: layout.nameBox ? [layout.nameBox.x, layout.nameBox.y, layout.nameBox.width, layout.nameBox.height] : null,
    title_box: row.title ? [layout.titleBox.x, layout.titleBox.y, layout.titleBox.width, layout.titleBox.height] : null,
    image_box: row.image_url && layout.imageBox ? [layout.imageBox.x, layout.imageBox.y, layout.imageBox.width, layout.imageBox.height] : null,
  };
}

async function loadImage(url) {
  if (state.imageCache.has(url)) {
    return state.imageCache.get(url);
  }
  const image = new Image();
  image.decoding = "async";
  const promise = new Promise((resolve, reject) => {
    image.onload = () => resolve(image);
    image.onerror = reject;
  });
  image.src = url;
  await promise;
  state.imageCache.set(url, image);
  return image;
}

async function exportPlate() {
  const exportRows = collectExportRows();
  if (!exportRows.length) {
    setStatus("No valid rows are ready for export.", true);
    return;
  }

  const rowsWithImages = state.rows.filter((row) => row.image_url);
  await Promise.all(rowsWithImages.map((row) => loadImage(row.image_url).catch(() => null)));

  const payload = {
    settings: getSettings(),
    tags: collectExportRows(),
  };

  setStatus(`Exporting ${payload.tags.length} nametags…`);

  try {
    const response = await fetch("/api/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!response.ok) {
      const data = await readJsonResponse(response, "Export failed.");
      throw new Error(data.error || "Export failed.");
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    const contentDisposition = response.headers.get("Content-Disposition") || "";
    const match = /filename=\"?([^\";]+)\"?/.exec(contentDisposition);
    link.download = match ? match[1] : "nametag-plate.3mf";
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    const perFile = payload.settings.export_columns > 0 && payload.settings.export_rows > 0
      ? payload.settings.export_columns * payload.settings.export_rows
      : payload.tags.length;
    const fileCount = Math.ceil(payload.tags.length / perFile);
    const noun = fileCount > 1 ? ".3mf files in a .zip bundle" : "a single .3mf plate";
    setStatus(`Export complete. Downloaded ${payload.tags.length} tags as ${noun}.`);
  } catch (error) {
    setStatus(error.message, true);
  }
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}
