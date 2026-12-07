/** Employee Workspace: Profile and Authorized Document Library. */

import {
  apiJson,
  categoryBadge,
  escapeHtml,
  formatBytes,
  openDocumentPreview,
  showToast,
} from "./api.js";

let authorizedDocs = [];

export function initEmployeePortal() {
  document.getElementById("emp-doc-search").addEventListener("input", renderAuthorizedDocuments);
  document.getElementById("emp-doc-category").addEventListener("change", renderAuthorizedDocuments);
}

export async function refreshEmployeePortal(user) {
  document.getElementById("emp-portal-identity").textContent =
    `${user.employee_code} · ${user.full_name}`;

  document.getElementById("emp-profile-card").innerHTML = `
    <div class="profile-item"><label>Employee ID</label><div>${escapeHtml(user.employee_code)}</div></div>
    <div class="profile-item"><label>Full Name</label><div>${escapeHtml(user.full_name)}</div></div>
    <div class="profile-item"><label>Email</label><div>${escapeHtml(user.email)}</div></div>
    <div class="profile-item"><label>Department</label><div>${escapeHtml(user.department)}</div></div>
    <div class="profile-item"><label>Job Role</label><div>${escapeHtml(user.job_role)}</div></div>
    <div class="profile-item"><label>Account Status</label><div><span class="badge badge-green">APPROVED · ACTIVE</span></div></div>
  `;

  try {
    const data = await apiJson("/api/employee/documents");
    authorizedDocs = data.documents || [];
    renderAuthorizedDocuments();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderAuthorizedDocuments() {
  const tbody = document.getElementById("emp-documents-body");
  const query = (document.getElementById("emp-doc-search").value || "").trim().toLowerCase();
  const category = document.getElementById("emp-doc-category").value;

  const filtered = authorizedDocs.filter((doc) => {
    if (category && doc.category !== category) return false;
    if (!query) return true;
    return (
      doc.file_code.toLowerCase().includes(query) ||
      doc.title.toLowerCase().includes(query) ||
      doc.department.toLowerCase().includes(query) ||
      doc.file_extension.toLowerCase().includes(query)
    );
  });

  if (filtered.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:#64748b;">No authorized documents available.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map(
      (doc) => `
      <tr>
        <td><strong>${escapeHtml(doc.file_code)}</strong></td>
        <td>
          <div><strong>${escapeHtml(doc.title)}</strong></div>
          <div style="font-size:0.77rem;color:#64748b;">${escapeHtml(doc.original_filename)}</div>
        </td>
        <td>${categoryBadge(doc.category)}</td>
        <td>${escapeHtml(doc.department)}</td>
        <td><code>${escapeHtml(doc.file_extension)}</code> · ${formatBytes(doc.file_size)}</td>
        <td>
          <div class="btn-row">
            <button class="btn btn-outline btn-sm" data-emp-preview="${doc.id}">Preview</button>
            <a class="btn btn-primary btn-sm" href="/api/documents/${doc.id}/download">Download</a>
          </div>
        </td>
      </tr>
    `
    )
    .join("");

  tbody.querySelectorAll("[data-emp-preview]").forEach((btn) => {
    btn.addEventListener("click", () => openDocumentPreview(Number(btn.dataset.empPreview)));
  });
}
