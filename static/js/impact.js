/** Permission Impact Assessment & History (Bipartite Graph Theory). */

import {
  apiJson,
  confirmAction,
  escapeHtml,
  showToast,
} from "./api.js";

let scenarioChanges = [];
let employeesList = [];
let filesList = [];
let currentGraphBlobUrl = null;
let onCommittedCallback = () => {};

export function initImpactSection(onCommitted) {
  onCommittedCallback = onCommitted || (() => {});

  document.getElementById("stage-change-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const empId = Number(document.getElementById("impact-emp-select").value);
    const fileId = Number(document.getElementById("impact-file-select").value);
    const permType = document.getElementById("impact-type-select").value;
    const newVal = Number(document.getElementById("impact-value-select").value);
    if (!empId || !fileId) return;

    stageProposedChange({
      employee_id: empId,
      file_id: fileId,
      permission_type: permType,
      new_value: newVal,
    });
    await runImpactPreview();
  });

  document.getElementById("clear-scenario-btn").addEventListener("click", async () => {
    scenarioChanges = [];
    renderScenarioList();
    await runImpactPreview();
  });

  document.getElementById("preview-impact-btn").addEventListener("click", runImpactPreview);
  document.getElementById("graph-dept-select").addEventListener("change", refreshGraphImage);

  document.getElementById("commit-impact-btn").addEventListener("click", async () => {
    if (scenarioChanges.length === 0) return;
    const ok = await confirmAction({
      title: "Confirm Permission Changes",
      message: `Apply ${scenarioChanges.length} staged permission change(s) to the database and record them in history?`,
      confirmLabel: "Apply Changes",
      danger: false,
    });
    if (!ok) return;

    try {
      const note = document.getElementById("impact-commit-note").value.trim();
      const res = await apiJson("/api/impact/commit", {
        method: "POST",
        body: { changes: scenarioChanges, note },
      });
      showToast(res.message, "success");
      scenarioChanges = [];
      document.getElementById("impact-commit-note").value = "";
      renderScenarioList();
      await refreshImpactSection();
      onCommittedCallback();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("clear-history-btn").addEventListener("click", async () => {
    const ok = await confirmAction({
      title: "Clear Permission Change History",
      message: "Are you sure you want to clear the entire permission change history? This action cannot be undone.",
      confirmLabel: "Confirm",
      danger: true,
    });
    if (!ok) return;

    try {
      const res = await apiJson("/api/impact/logs", { method: "DELETE" });
      showToast(res.message || "Permission change history cleared.", "success");
      await refreshChangeHistory();
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

export function stageProposedChange(proposal) {
  const idx = scenarioChanges.findIndex(
    (c) =>
      c.employee_id === proposal.employee_id &&
      c.file_id === proposal.file_id &&
      c.permission_type === proposal.permission_type
  );
  if (idx >= 0) {
    scenarioChanges[idx] = proposal;
  } else {
    scenarioChanges.push(proposal);
  }
  renderScenarioList();
}

export async function refreshImpactSection() {
  const permData = await apiJson("/api/management/permissions");
  employeesList = permData.employees || [];
  filesList = permData.files || [];

  const empSelect = document.getElementById("impact-emp-select");
  const prevEmp = empSelect.value;
  empSelect.innerHTML = employeesList
    .map(
      (e) =>
        `<option value="${e.id}">${escapeHtml(e.employee_code)} — ${escapeHtml(e.full_name)} (${escapeHtml(e.department)})</option>`
    )
    .join("");
  if ([...empSelect.options].some((o) => o.value === prevEmp)) empSelect.value = prevEmp;

  const fileSelect = document.getElementById("impact-file-select");
  const prevFile = fileSelect.value;
  fileSelect.innerHTML = filesList
    .map(
      (f) =>
        `<option value="${f.id}">${escapeHtml(f.file_code)} — ${escapeHtml(f.title)} [${escapeHtml(f.category)}]</option>`
    )
    .join("");
  if ([...fileSelect.options].some((o) => o.value === prevFile)) fileSelect.value = prevFile;

  populateGraphDepartmentSelect();
  renderScenarioList();
  await Promise.all([runImpactPreview(), refreshChangeHistory()]);
}

function populateGraphDepartmentSelect() {
  const deptSelect = document.getElementById("graph-dept-select");
  const prevDept = deptSelect.value;
  const departments = [
    ...new Set([
      ...employeesList.map((e) => (e.department || "").trim()),
      ...filesList.map((f) => (f.department || "").trim()),
    ].filter(Boolean)),
  ].sort((a, b) => a.localeCompare(b));

  if (departments.length === 0) {
    deptSelect.innerHTML = `<option value="">No Departments</option>`;
    return;
  }

  deptSelect.innerHTML = departments
    .map((dept) => `<option value="${escapeHtml(dept)}">${escapeHtml(dept)}</option>`)
    .join("");

  if (prevDept && departments.includes(prevDept)) {
    deptSelect.value = prevDept;
  } else {
    deptSelect.value = departments[0];
  }
}

function renderScenarioList() {
  const listEl = document.getElementById("scenario-list");
  document.getElementById("scenario-count").textContent = scenarioChanges.length;

  if (scenarioChanges.length === 0) {
    listEl.innerHTML = `<li class="staged-item" style="color:#64748b;">No permission proposals staged yet.</li>`;
    document.getElementById("commit-impact-btn").disabled = true;
    return;
  }

  listEl.innerHTML = scenarioChanges
    .map((ch, idx) => {
      const emp = employeesList.find((e) => e.id === ch.employee_id);
      const doc = filesList.find((f) => f.id === ch.file_id);
      const empLabel = emp ? `${emp.employee_code} (${emp.full_name})` : `Emp #${ch.employee_id}`;
      const fileLabel = doc ? `${doc.file_code} (${doc.title})` : `Doc #${ch.file_id}`;
      const typeTag =
        ch.permission_type === "ACTUAL"
          ? `<span class="badge badge-blue">ACTUAL</span>`
          : `<span class="badge badge-slate">EXPECTED</span>`;
      const valTag =
        ch.new_value === 1
          ? `<span class="badge badge-green">1 (Access)</span>`
          : `<span class="badge badge-red">0 (No Access)</span>`;
      return `
        <li class="staged-item">
          <div>
            <div><strong>${escapeHtml(empLabel)}</strong> → ${escapeHtml(fileLabel)}</div>
            <div style="margin-top:2px;">${typeTag} ${valTag}</div>
          </div>
          <button class="btn btn-outline btn-sm" data-remove-idx="${idx}" type="button">Remove</button>
        </li>
      `;
    })
    .join("");

  listEl.querySelectorAll("[data-remove-idx]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      scenarioChanges.splice(Number(btn.dataset.removeIdx), 1);
      renderScenarioList();
      await runImpactPreview();
    });
  });
}

export async function runImpactPreview() {
  try {
    const sim = await apiJson("/api/impact/simulate", {
      method: "POST",
      body: { changes: scenarioChanges },
    });
    renderAlerts(sim.alerts || []);

    const hasEffective = (sim.effective_changes || []).length > 0;
    document.getElementById("commit-impact-btn").disabled = !hasEffective;

    await refreshGraphImage();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function refreshGraphImage() {
  const department = document.getElementById("graph-dept-select").value;
  try {
    const resp = await fetch("/api/impact/graph.png", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ changes: scenarioChanges, department }),
    });
    if (!resp.ok) return;
    const blob = await resp.blob();
    if (currentGraphBlobUrl) {
      URL.revokeObjectURL(currentGraphBlobUrl);
    }
    currentGraphBlobUrl = URL.createObjectURL(blob);
    document.getElementById("impact-graph-img").src = currentGraphBlobUrl;
  } catch (_err) {
    showToast("Could not render bipartite graph.", "error");
  }
}

function renderAlerts(alerts) {
  const container = document.getElementById("impact-alerts-box");
  if (!alerts.length) {
    container.innerHTML = "";
    return;
  }
  container.innerHTML = alerts
    .map(
      (a) =>
        `<div class="alert-banner ${escapeHtml(a.severity)}"><strong>${escapeHtml(a.type)}:</strong> ${escapeHtml(a.message)}</div>`
    )
    .join("");
}

export async function refreshChangeHistory() {
  const data = await apiJson("/api/impact/logs");
  const tbody = document.getElementById("change-logs-body");
  const history = data.history || [];
  if (!history.length) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:#64748b;">No permission changes recorded yet.</td></tr>`;
    return;
  }

  tbody.innerHTML = history
    .map(
      (h) => `
      <tr>
        <td>${escapeHtml(h.changed_at)}</td>
        <td><strong>${escapeHtml(h.employee_code)}</strong> — ${escapeHtml(h.employee_name)}</td>
        <td><strong>${escapeHtml(h.file_code)}</strong> — ${escapeHtml(h.file_title)}</td>
        <td><span class="badge ${h.permission_type === "ACTUAL" ? "badge-blue" : "badge-slate"}">${escapeHtml(h.permission_type)}</span></td>
        <td><code>${h.previous_value} → ${h.new_value}</code></td>
        <td>${escapeHtml(h.admin_name)}</td>
        <td>${escapeHtml(h.note || "—")}</td>
      </tr>
    `
    )
    .join("");
}
