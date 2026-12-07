/** Administrator Sections: Employee Management, Document Repository, and Binary Permissions. */

import {
  apiJson,
  categoryBadge,
  confirmAction,
  escapeHtml,
  formatBytes,
  openDocumentPreview,
  showToast,
} from "./api.js";

let employeesCache = [];
let filesCache = [];
let matrixState = {
  employees: [],
  files: [],
  actualSet: new Set(),
  expectedSet: new Set(),
};

let onStateChangedCallback = () => {};

export function initManagementSection(onStateChanged) {
  onStateChangedCallback = onStateChanged || (() => {});

  // Drawers for Add Employee / Upload Document
  const addEmpDrawer = document.getElementById("add-employee-drawer");
  document.getElementById("toggle-add-emp-btn").addEventListener("click", () => {
    addEmpDrawer.classList.toggle("hidden");
  });
  document.getElementById("cancel-add-emp-btn").addEventListener("click", () => {
    addEmpDrawer.classList.add("hidden");
  });

  const uploadDrawer = document.getElementById("upload-file-drawer");
  document.getElementById("toggle-upload-file-btn").addEventListener("click", () => {
    uploadDrawer.classList.toggle("hidden");
  });
  document.getElementById("cancel-upload-file-btn").addEventListener("click", () => {
    uploadDrawer.classList.add("hidden");
  });

  // Add Employee
  document.getElementById("add-employee-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiJson("/api/management/employees", {
        method: "POST",
        body: {
          employee_code: document.getElementById("add-emp-code").value,
          full_name: document.getElementById("add-emp-name").value,
          email: document.getElementById("add-emp-email").value,
          department: document.getElementById("add-emp-dept").value,
          role: document.getElementById("add-emp-role").value,
          password: document.getElementById("add-emp-password").value,
        },
      });
      e.target.reset();
      addEmpDrawer.classList.add("hidden");
      showToast("Employee record added.", "success");
      await refreshManagementData();
      onStateChangedCallback();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("emp-search-input").addEventListener("input", renderEmployeesTable);
  document.getElementById("file-search-input").addEventListener("input", renderFilesTable);

  // Edit Employee Modal
  document.getElementById("edit-emp-cancel").addEventListener("click", () => {
    document.getElementById("edit-emp-modal").classList.add("hidden");
  });
  document.getElementById("edit-emp-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = document.getElementById("edit-emp-id").value;
    try {
      await apiJson(`/api/management/employees/${id}`, {
        method: "PUT",
        body: {
          employee_code: document.getElementById("edit-emp-code").value,
          full_name: document.getElementById("edit-emp-name").value,
          email: document.getElementById("edit-emp-email").value,
          department: document.getElementById("edit-emp-dept").value,
          role: document.getElementById("edit-emp-role").value,
          is_active: Number(document.getElementById("edit-emp-active").value),
          password: document.getElementById("edit-emp-password").value,
        },
      });
      document.getElementById("edit-emp-modal").classList.add("hidden");
      showToast("Employee updated.", "success");
      await refreshManagementData();
      onStateChangedCallback();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Upload Document
  document.getElementById("upload-file-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const formData = new FormData();
    formData.append("file_code", document.getElementById("up-file-code").value);
    formData.append("category", document.getElementById("up-file-category").value);
    formData.append("title", document.getElementById("up-file-title").value);
    formData.append("department", document.getElementById("up-file-dept").value);
    formData.append("description", document.getElementById("up-file-desc").value);
    const fileInput = document.getElementById("up-file-input");
    if (fileInput.files[0]) {
      formData.append("document", fileInput.files[0]);
    }
    try {
      await apiJson("/api/management/files", {
        method: "POST",
        body: formData,
      });
      e.target.reset();
      document.getElementById("up-file-category").value = "Department-wise";
      uploadDrawer.classList.add("hidden");
      showToast("Document uploaded to repository.", "success");
      await refreshManagementData();
      onStateChangedCallback();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Edit Document Modal
  document.getElementById("edit-file-cancel").addEventListener("click", () => {
    document.getElementById("edit-file-modal").classList.add("hidden");
  });
  document.getElementById("edit-file-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = document.getElementById("edit-file-id").value;
    const formData = new FormData();
    formData.append("file_code", document.getElementById("edit-file-code").value);
    formData.append("category", document.getElementById("edit-file-category").value);
    formData.append("title", document.getElementById("edit-file-title").value);
    formData.append("department", document.getElementById("edit-file-dept").value);
    formData.append("description", document.getElementById("edit-file-desc").value);
    const replacement = document.getElementById("edit-file-upload").files[0];
    if (replacement) {
      formData.append("document", replacement);
    }
    try {
      await apiJson(`/api/management/files/${id}`, {
        method: "PUT",
        body: formData,
      });
      document.getElementById("edit-file-modal").classList.add("hidden");
      showToast("Document record updated.", "success");
      await refreshManagementData();
      onStateChangedCallback();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Permissions focus selectors
  document.getElementById("perm-focus-mode").addEventListener("change", () => {
    populateMatrixTargets();
    renderPermissionsMatrix();
  });
  document.getElementById("perm-focus-target").addEventListener("change", renderPermissionsMatrix);
}

export async function refreshManagementData() {
  const [empRes, fileRes, permRes] = await Promise.all([
    apiJson("/api/management/employees"),
    apiJson("/api/management/files"),
    apiJson("/api/management/permissions"),
  ]);
  employeesCache = empRes.employees || [];
  filesCache = fileRes.files || [];
  matrixState = {
    employees: permRes.employees || [],
    files: permRes.files || [],
    actualSet: new Set((permRes.actual_pairs || []).map(([u, f]) => `${u}:${f}`)),
    expectedSet: new Set((permRes.expected_pairs || []).map(([u, f]) => `${u}:${f}`)),
  };

  renderEmployeesTable();
  renderFilesTable();
  populateMatrixTargets();
  renderPermissionsMatrix();
}

function renderEmployeesTable() {
  const tbody = document.getElementById("employees-table-body");
  const query = (document.getElementById("emp-search-input").value || "").trim().toLowerCase();

  const filtered = employeesCache.filter((emp) => {
    if (!query) return true;
    return (
      emp.employee_code.toLowerCase().includes(query) ||
      emp.full_name.toLowerCase().includes(query) ||
      emp.email.toLowerCase().includes(query) ||
      emp.department.toLowerCase().includes(query)
    );
  });

  if (filtered.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:#64748b;">No employee records found.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map((emp) => {
      let statusBadge = `<span class="badge badge-green">APPROVED · ACTIVE</span>`;
      if (emp.registration_status === "PENDING") {
        statusBadge = `<span class="badge badge-amber">PENDING APPROVAL</span>`;
      } else if (emp.registration_status === "REJECTED") {
        statusBadge = `<span class="badge badge-red">REJECTED</span>`;
      } else if (emp.is_active !== 1) {
        statusBadge = `<span class="badge badge-slate">INACTIVE</span>`;
      }

      const approvalButtons =
        emp.registration_status === "PENDING"
          ? `<button class="btn btn-success btn-sm" data-approve-emp="${emp.id}">Approve</button>
             <button class="btn btn-warning btn-sm" data-reject-emp="${emp.id}">Reject</button>`
          : "";

      const managePermsBtn =
        emp.registration_status === "APPROVED" && emp.is_active === 1
          ? `<button class="btn btn-outline btn-sm" data-perm-emp="${emp.id}">Permissions</button>`
          : "";

      return `
        <tr>
          <td><strong>${escapeHtml(emp.employee_code)}</strong></td>
          <td>
            <div>${escapeHtml(emp.full_name)}</div>
            <div style="font-size:0.77rem;color:#64748b;">${escapeHtml(emp.email)}</div>
          </td>
          <td>
            <div>${escapeHtml(emp.department)}</div>
            <div style="font-size:0.77rem;color:#64748b;">${escapeHtml(emp.role)}</div>
          </td>
          <td>${statusBadge}</td>
          <td><code>A=${emp.actual_count}</code> · <code>E=${emp.expected_count}</code></td>
          <td>
            <div class="btn-row">
              ${approvalButtons}
              ${managePermsBtn}
              <button class="btn btn-outline btn-sm" data-edit-emp="${emp.id}">Edit</button>
              <button class="btn btn-danger btn-sm" data-delete-emp="${emp.id}">Delete</button>
            </div>
          </td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("[data-approve-emp]").forEach((btn) => {
    btn.addEventListener("click", () => handleRegistrationDecision(Number(btn.dataset.approveEmp), "APPROVED"));
  });
  tbody.querySelectorAll("[data-reject-emp]").forEach((btn) => {
    btn.addEventListener("click", () => handleRegistrationDecision(Number(btn.dataset.rejectEmp), "REJECTED"));
  });
  tbody.querySelectorAll("[data-perm-emp]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.getElementById("perm-focus-mode").value = "employee";
      populateMatrixTargets();
      document.getElementById("perm-focus-target").value = btn.dataset.permEmp;
      renderPermissionsMatrix();
      document.getElementById("sec-permissions").scrollIntoView({ behavior: "smooth" });
    });
  });
  tbody.querySelectorAll("[data-edit-emp]").forEach((btn) => {
    btn.addEventListener("click", () => openEditEmployeeModal(Number(btn.dataset.editEmp)));
  });
  tbody.querySelectorAll("[data-delete-emp]").forEach((btn) => {
    btn.addEventListener("click", () => handleDeleteEmployee(Number(btn.dataset.deleteEmp)));
  });
}

async function handleRegistrationDecision(empId, status) {
  const emp = employeesCache.find((e) => e.id === empId);
  if (status === "REJECTED") {
    const ok = await confirmAction({
      title: "Reject Employee Registration",
      message: `Reject registration request for ${emp ? emp.full_name : "this employee"}?`,
      confirmLabel: "Reject",
    });
    if (!ok) return;
  }
  try {
    await apiJson(`/api/management/employees/${empId}/status`, {
      method: "POST",
      body: { status },
    });
    showToast(`Registration ${status.toLowerCase()}.`, "success");
    await refreshManagementData();
    onStateChangedCallback();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function openEditEmployeeModal(empId) {
  const emp = employeesCache.find((e) => e.id === empId);
  if (!emp) return;
  document.getElementById("edit-emp-id").value = emp.id;
  document.getElementById("edit-emp-code").value = emp.employee_code;
  document.getElementById("edit-emp-name").value = emp.full_name;
  document.getElementById("edit-emp-email").value = emp.email;
  document.getElementById("edit-emp-dept").value = emp.department;
  document.getElementById("edit-emp-role").value = emp.role;
  document.getElementById("edit-emp-active").value = String(emp.is_active);
  document.getElementById("edit-emp-password").value = "";
  document.getElementById("edit-emp-modal").classList.remove("hidden");
}

async function handleDeleteEmployee(empId) {
  const emp = employeesCache.find((e) => e.id === empId);
  const ok = await confirmAction({
    title: "Delete Employee Record",
    message: `Permanently delete ${emp ? `${emp.employee_code} (${emp.full_name})` : "this employee"} and their permission records?`,
    confirmLabel: "Delete Employee",
  });
  if (!ok) return;
  try {
    await apiJson(`/api/management/employees/${empId}`, { method: "DELETE" });
    showToast("Employee deleted.", "success");
    await refreshManagementData();
    onStateChangedCallback();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderFilesTable() {
  const tbody = document.getElementById("files-table-body");
  const query = (document.getElementById("file-search-input").value || "").trim().toLowerCase();

  const filtered = filesCache.filter((doc) => {
    if (!query) return true;
    return (
      doc.file_code.toLowerCase().includes(query) ||
      doc.title.toLowerCase().includes(query) ||
      doc.category.toLowerCase().includes(query) ||
      doc.department.toLowerCase().includes(query) ||
      doc.file_extension.toLowerCase().includes(query)
    );
  });

  if (filtered.length === 0) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:#64748b;">No documents uploaded yet.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map(
      (doc) => `
      <tr>
        <td><strong>${escapeHtml(doc.file_code)}</strong></td>
        <td>
          <div>${escapeHtml(doc.title)}</div>
          <div style="font-size:0.77rem;color:#64748b;">${escapeHtml(doc.original_filename)}</div>
        </td>
        <td>${categoryBadge(doc.category)}</td>
        <td>${escapeHtml(doc.department)}</td>
        <td>
          <div><code>${escapeHtml(doc.file_extension)}</code></div>
          <div style="font-size:0.77rem;color:#64748b;">${formatBytes(doc.file_size)}</div>
        </td>
        <td><code>A=${doc.actual_users_count}</code> · <code>E=${doc.expected_users_count}</code></td>
        <td>
          <div class="btn-row">
            ${doc.category === "Public" ? `<button class="btn btn-primary btn-sm" data-grant-all-file="${doc.id}">Grant Access to All Employees</button>` : ""}
            <button class="btn btn-outline btn-sm" data-perm-file="${doc.id}">Permissions</button>
            <button class="btn btn-outline btn-sm" data-preview-file="${doc.id}">Preview</button>
            <a class="btn btn-outline btn-sm" href="/api/documents/${doc.id}/download">Download</a>
            <button class="btn btn-outline btn-sm" data-edit-file="${doc.id}">Edit</button>
            <button class="btn btn-danger btn-sm" data-delete-file="${doc.id}">Delete</button>
          </div>
        </td>
      </tr>
    `
    )
    .join("");

  tbody.querySelectorAll("[data-grant-all-file]").forEach((btn) => {
    btn.addEventListener("click", () => handleGrantAllEmployees(Number(btn.dataset.grantAllFile)));
  });
  tbody.querySelectorAll("[data-perm-file]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.getElementById("perm-focus-mode").value = "file";
      populateMatrixTargets();
      document.getElementById("perm-focus-target").value = btn.dataset.permFile;
      renderPermissionsMatrix();
      document.getElementById("sec-permissions").scrollIntoView({ behavior: "smooth" });
    });
  });
  tbody.querySelectorAll("[data-preview-file]").forEach((btn) => {
    btn.addEventListener("click", () => openDocumentPreview(Number(btn.dataset.previewFile)));
  });
  tbody.querySelectorAll("[data-edit-file]").forEach((btn) => {
    btn.addEventListener("click", () => openEditFileModal(Number(btn.dataset.editFile)));
  });
  tbody.querySelectorAll("[data-delete-file]").forEach((btn) => {
    btn.addEventListener("click", () => handleDeleteFile(Number(btn.dataset.deleteFile)));
  });
}

function openEditFileModal(fileId) {
  const doc = filesCache.find((f) => f.id === fileId);
  if (!doc) return;
  document.getElementById("edit-file-id").value = doc.id;
  document.getElementById("edit-file-code").value = doc.file_code;
  document.getElementById("edit-file-category").value = doc.category === "Public" ? "Public" : "Department-wise";
  document.getElementById("edit-file-title").value = doc.title;
  document.getElementById("edit-file-dept").value = doc.department;
  document.getElementById("edit-file-desc").value = doc.description || "";
  document.getElementById("edit-file-upload").value = "";
  document.getElementById("edit-file-modal").classList.remove("hidden");
}

async function handleGrantAllEmployees(fileId) {
  const doc = filesCache.find((f) => f.id === fileId);
  const ok = await confirmAction({
    title: "Grant Access to All Employees",
    message: `Set Actual Permission = 1 for all approved employees on Public document ${doc ? `${doc.file_code} (${doc.title})` : "this document"}?`,
    confirmLabel: "Grant Access to All Employees",
    danger: false,
  });
  if (!ok) return;
  try {
    const res = await apiJson(`/api/management/files/${fileId}/grant-all`, { method: "POST" });
    showToast(res.message, "success");
    await refreshManagementData();
    onStateChangedCallback();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function handleDeleteFile(fileId) {
  const doc = filesCache.find((f) => f.id === fileId);
  const ok = await confirmAction({
    title: "Delete Document Record",
    message: `Permanently delete ${doc ? `${doc.file_code} (${doc.title})` : "this document"} and remove the stored file?`,
    confirmLabel: "Delete Document",
  });
  if (!ok) return;
  try {
    await apiJson(`/api/management/files/${fileId}`, { method: "DELETE" });
    showToast("Document deleted.", "success");
    await refreshManagementData();
    onStateChangedCallback();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function populateMatrixTargets() {
  const mode = document.getElementById("perm-focus-mode").value;
  const select = document.getElementById("perm-focus-target");
  const prevVal = select.value;

  if (mode === "employee") {
    select.innerHTML = matrixState.employees
      .map(
        (e) =>
          `<option value="${e.id}">${escapeHtml(e.employee_code)} — ${escapeHtml(e.full_name)} (${escapeHtml(e.department)})</option>`
      )
      .join("");
  } else {
    select.innerHTML = matrixState.files
      .map(
        (f) =>
          `<option value="${f.id}">${escapeHtml(f.file_code)} — ${escapeHtml(f.title)} (${escapeHtml(f.department)})</option>`
      )
      .join("");
  }

  if (prevVal && Array.from(select.options).some((o) => o.value === prevVal)) {
    select.value = prevVal;
  }
}

function renderPermissionsMatrix() {
  const mode = document.getElementById("perm-focus-mode").value;
  const targetId = Number(document.getElementById("perm-focus-target").value);
  const headerCol = document.getElementById("perm-target-col-header");
  const tbody = document.getElementById("permissions-matrix-body");

  headerCol.textContent = mode === "employee" ? "Document" : "Approved Employee";

  if (!targetId) {
    tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:#64748b;">Add at least one approved employee and one document to assign permissions.</td></tr>`;
    return;
  }

  const items = mode === "employee" ? matrixState.files : matrixState.employees;
  if (items.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:#64748b;">No records available.</td></tr>`;
    return;
  }

  tbody.innerHTML = items
    .map((item) => {
      const empId = mode === "employee" ? targetId : item.id;
      const fileId = mode === "employee" ? item.id : targetId;
      const key = `${empId}:${fileId}`;
      const actual = matrixState.actualSet.has(key) ? 1 : 0;
      const expected = matrixState.expectedSet.has(key) ? 1 : 0;

      let stateHtml = `<span class="badge badge-green">Match (0 = 0)</span>`;
      if (actual === 1 && expected === 1) {
        stateHtml = `<span class="badge badge-green">Match (1 = 1)</span>`;
      } else if (actual === 1 && expected === 0) {
        stateHtml = `<span class="badge badge-red">Extra (A=1, E=0)</span>`;
      } else if (actual === 0 && expected === 1) {
        stateHtml = `<span class="badge badge-amber">Missing (A=0, E=1)</span>`;
      }

      const labelHtml =
        mode === "employee"
          ? `<strong>${escapeHtml(item.file_code)}</strong> — ${escapeHtml(item.title)}`
          : `<strong>${escapeHtml(item.employee_code)}</strong> — ${escapeHtml(item.full_name)}`;
      const extraMeta =
        mode === "employee"
          ? categoryBadge(item.category)
          : escapeHtml(item.role);

      return `
        <tr>
          <td>${labelHtml}</td>
          <td>${escapeHtml(item.department)}</td>
          <td>${extraMeta}</td>
          <td>
            <button class="toggle-pill ${actual ? "on" : "off"}" data-toggle-actual="${empId}:${fileId}" data-next="${actual ? 0 : 1}">
              ${actual ? "1 — Access" : "0 — No Access"}
            </button>
          </td>
          <td>
            <span class="badge ${expected ? "badge-green" : "badge-slate"}" title="Calculated automatically from document Category and department">
              ${expected ? "1 — Expected (Auto)" : "0 — Not Expected (Auto)"}
            </span>
          </td>
          <td>${stateHtml}</td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("[data-toggle-actual]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const [empId, fileId] = btn.dataset.toggleActual.split(":").map(Number);
      const hasAccess = Number(btn.dataset.next);
      try {
        await apiJson("/api/management/permissions/actual", {
          method: "PUT",
          body: { employee_id: empId, file_id: fileId, has_access: hasAccess },
        });
        await refreshManagementData();
        onStateChangedCallback();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}
