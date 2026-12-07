/** Shared HTTP client, HTML escaping, toast notifications, and modals. */

export function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export function formatBytes(bytes) {
  const num = Number(bytes) || 0;
  if (num < 1024) return `${num} B`;
  if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`;
  return `${(num / (1024 * 1024)).toFixed(2)} MB`;
}

export function categoryBadge(category) {
  const cls = category === "Public" ? "badge-green" : "badge-blue";
  return `<span class="badge ${cls}">${escapeHtml(category || "Department-wise")}</span>`;
}

export function showToast(message, type = "info") {
  const container = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => {
    el.remove();
  }, 3800);
}

export async function apiJson(url, options = {}) {
  const opts = { ...options };
  opts.credentials = "same-origin";
  if (opts.body && !(opts.body instanceof FormData)) {
    opts.headers = {
      "Content-Type": "application/json",
      ...(opts.headers || {}),
    };
    if (typeof opts.body !== "string") {
      opts.body = JSON.stringify(opts.body);
    }
  }
  const resp = await fetch(url, opts);
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.error || `Request failed (${resp.status})`);
  }
  return data;
}

export function confirmAction({ title, message, confirmLabel = "Confirm", danger = true }) {
  return new Promise((resolve) => {
    const modal = document.getElementById("confirm-modal");
    const titleEl = document.getElementById("confirm-modal-title");
    const msgEl = document.getElementById("confirm-modal-message");
    const okBtn = document.getElementById("confirm-ok-btn");
    const cancelBtn = document.getElementById("confirm-cancel-btn");

    titleEl.textContent = title;
    msgEl.textContent = message;
    okBtn.textContent = confirmLabel;
    okBtn.className = danger ? "btn btn-danger" : "btn btn-success";
    modal.classList.remove("hidden");

    const cleanup = (result) => {
      modal.classList.add("hidden");
      okBtn.removeEventListener("click", onOk);
      cancelBtn.removeEventListener("click", onCancel);
      resolve(result);
    };

    const onOk = () => cleanup(true);
    const onCancel = () => cleanup(false);

    okBtn.addEventListener("click", onOk);
    cancelBtn.addEventListener("click", onCancel);
  });
}

export async function openDocumentPreview(fileId) {
  const modal = document.getElementById("preview-modal");
  const titleEl = document.getElementById("preview-modal-title");
  const subEl = document.getElementById("preview-modal-subtitle");
  const bodyEl = document.getElementById("preview-body");
  const downloadEl = document.getElementById("preview-download-link");

  bodyEl.innerHTML = `<div class="preview-fallback"><p>Loading document preview...</p></div>`;
  modal.classList.remove("hidden");

  try {
    const info = await apiJson(`/api/documents/${fileId}/preview-info`);
    titleEl.textContent = `${info.file_code} — ${info.title}`;
    subEl.textContent = `${info.original_filename} (${info.format_label})`;
    downloadEl.href = info.download_url;

    if (info.preview_supported && info.preview_url) {
      bodyEl.innerHTML = `<iframe src="${escapeHtml(info.preview_url)}?t=${Date.now()}" title="Document PDF Preview"></iframe>`;
    } else {
      bodyEl.innerHTML = `
        <div class="preview-fallback">
          <h4>In-Browser Preview Unavailable</h4>
          <p>${escapeHtml(info.unavailable_reason || "Preview is not supported for this format.")}</p>
          <a class="btn btn-primary" href="${escapeHtml(info.download_url)}">Download Original File</a>
        </div>
      `;
    }
  } catch (err) {
    modal.classList.add("hidden");
    showToast(err.message, "error");
  }
}

export function initSharedModals() {
  const previewModal = document.getElementById("preview-modal");
  document.getElementById("preview-close-btn").addEventListener("click", () => {
    previewModal.classList.add("hidden");
    document.getElementById("preview-body").innerHTML = "";
  });
}
