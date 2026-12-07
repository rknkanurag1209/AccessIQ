/** Permission Auditing & Analysis (Set Theory and Boolean Logic). */

import { apiJson, escapeHtml, showToast } from "./api.js";

let onSendToImpactCallback = () => {};

export function initAuditSection(onSendToImpact) {
  onSendToImpactCallback = onSendToImpact || (() => {});

  document.getElementById("run-audit-btn").addEventListener("click", refreshAuditAnalysis);
  [
    "audit-dept-filter",
    "audit-emp-filter",
    "audit-file-filter",
    "audit-status-filter",
  ].forEach((id) => {
    document.getElementById(id).addEventListener("change", refreshAuditAnalysis);
  });
}

export async function populateAuditFilters() {
  const permData = await apiJson("/api/management/permissions");
  const employees = permData.employees || [];
  const files = permData.files || [];

  const deptSelect = document.getElementById("audit-dept-filter");
  const prevDept = deptSelect.value;
  const depts = [...new Set(employees.map((e) => e.department))].sort();
  deptSelect.innerHTML =
    `<option value="">All Departments</option>` +
    depts.map((d) => `<option value="${escapeHtml(d)}">${escapeHtml(d)}</option>`).join("");
  if (depts.includes(prevDept)) deptSelect.value = prevDept;

  const empSelect = document.getElementById("audit-emp-filter");
  const prevEmp = empSelect.value;
  empSelect.innerHTML =
    `<option value="">All Employees</option>` +
    employees
      .map((e) => `<option value="${e.id}">${escapeHtml(e.employee_code)} — ${escapeHtml(e.full_name)}</option>`)
      .join("");
  if ([...empSelect.options].some((o) => o.value === prevEmp)) empSelect.value = prevEmp;

  const fileSelect = document.getElementById("audit-file-filter");
  const prevFile = fileSelect.value;
  fileSelect.innerHTML =
    `<option value="">All Documents</option>` +
    files
      .map((f) => `<option value="${f.id}">${escapeHtml(f.file_code)} — ${escapeHtml(f.title)}</option>`)
      .join("");
  if ([...fileSelect.options].some((o) => o.value === prevFile)) fileSelect.value = prevFile;
}

export async function refreshAuditAnalysis() {
  try {
    const params = new URLSearchParams();
    const dept = document.getElementById("audit-dept-filter").value;
    const empId = document.getElementById("audit-emp-filter").value;
    const fileId = document.getElementById("audit-file-filter").value;
    const status = document.getElementById("audit-status-filter").value;

    if (dept) params.set("department", dept);
    if (empId) params.set("employee_id", empId);
    if (fileId) params.set("file_id", fileId);
    if (status) params.set("status", status);

    const data = await apiJson(`/api/audit/analyze?${params.toString()}`);
    renderAuditSummary(data.summary);
    renderAuditTable(data.rows || []);
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderAuditSummary(summary) {
  document.getElementById("audit-total-u").textContent = summary.universal_count;
  document.getElementById("audit-eq-check").textContent = summary.equivalence_verified
    ? "Set Theory = Boolean Logic verified"
    : "Equivalence mismatch";
  document.getElementById("audit-match-count").textContent = summary.match_count;
  document.getElementById("audit-match-breakdown").textContent =
    `1=1: ${summary.match_both_1_count} · 0=0: ${summary.match_both_0_count}`;
  document.getElementById("audit-extra-count").textContent = summary.extra_count;
  document.getElementById("audit-missing-count").textContent = summary.missing_count;
}

function renderAuditTable(rows) {
  const tbody = document.getElementById("audit-table-body");
  if (rows.length === 0) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;color:#64748b;">No employee–document pairs match the selected filters.</td></tr>`;
    return;
  }

  tbody.innerHTML = rows
    .map((row) => {
      let badge = `<span class="badge badge-green">Match</span>`;
      let actionHtml = `<button class="btn btn-outline btn-sm" data-assess-emp="${row.employee_id}" data-assess-file="${row.file_id}" data-assess-val="${row.actual ? 0 : 1}">Propose Change</button>`;

      if (row.classification === "Extra") {
        badge = `<span class="badge badge-red">Extra</span>`;
        actionHtml = `<button class="btn btn-warning btn-sm" data-assess-emp="${row.employee_id}" data-assess-file="${row.file_id}" data-assess-val="0">Preview Revoke (1→0)</button>`;
      } else if (row.classification === "Missing") {
        badge = `<span class="badge badge-amber">Missing</span>`;
        actionHtml = `<button class="btn btn-primary btn-sm" data-assess-emp="${row.employee_id}" data-assess-file="${row.file_id}" data-assess-val="1">Preview Grant (0→1)</button>`;
      }

      return `
        <tr>
          <td>
            <strong>${escapeHtml(row.employee_code)}</strong> — ${escapeHtml(row.employee_name)}
            <div style="font-size:0.76rem;color:#64748b;">${escapeHtml(row.employee_department)}</div>
          </td>
          <td>
            <strong>${escapeHtml(row.file_code)}</strong> — ${escapeHtml(row.file_title)}
            <div style="font-size:0.76rem;color:#64748b;">${escapeHtml(row.category)} · ${escapeHtml(row.file_department)}</div>
          </td>
          <td class="audit-binary-cell"><code class="audit-binary-value">${row.actual}</code></td>
          <td class="audit-binary-cell"><code class="audit-binary-value">${row.expected}</code></td>
          <td>${badge}</td>
          <td class="audit-expr-cell"><code class="audit-expr-value">${escapeHtml(row.set_expression)}</code></td>
          <td class="audit-expr-cell"><code class="audit-expr-value">${escapeHtml(row.boolean_expression)}</code></td>
          <td>${actionHtml}</td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("[data-assess-emp]").forEach((btn) => {
    btn.addEventListener("click", () => {
      onSendToImpactCallback({
        employee_id: Number(btn.dataset.assessEmp),
        file_id: Number(btn.dataset.assessFile),
        permission_type: "ACTUAL",
        new_value: Number(btn.dataset.assessVal),
      });
    });
  });
}
