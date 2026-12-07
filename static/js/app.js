/** AccessIQ Main Controller: Session Bootstrap, First-Time Admin Setup, and Integrated Workspace Sync. */

import { apiJson, initSharedModals, showToast } from "./api.js";
import {
  initAuditSection,
  populateAuditFilters,
  refreshAuditAnalysis,
} from "./auditing.js";
import { initEmployeePortal, refreshEmployeePortal } from "./employee.js";
import {
  initImpactSection,
  refreshChangeHistory,
  refreshImpactSection,
  runImpactPreview,
  stageProposedChange,
} from "./impact.js";
import { initManagementSection, refreshManagementData } from "./management.js";

let currentUser = null;
let needsAdminSetup = false;

document.addEventListener("DOMContentLoaded", async () => {
  initSharedModals();
  initAuthForms();
  initSectionNavigation();
  initManagementSection(refreshAllAdminSections);
  initAuditSection(onSendAuditProposalToImpact);
  initImpactSection(refreshAllAdminSections);
  initEmployeePortal();

  await bootstrapSession();
});

function initAuthForms() {
  document.querySelectorAll("[data-auth-tab]").forEach((tab) => {
    tab.addEventListener("click", () => {
      const target = tab.dataset.authTab;
      document.querySelectorAll("[data-auth-tab]").forEach((b) => b.classList.remove("active"));
      tab.classList.add("active");

      document.getElementById("employee-login-form").classList.add("hidden");
      document.getElementById("employee-register-form").classList.add("hidden");
      document.getElementById("admin-login-panel").classList.add("hidden");

      if (target === "admin-login") {
        document.getElementById("admin-login-panel").classList.remove("hidden");
        toggleAdminSetupOrLogin();
      } else {
        document.getElementById(`${target}-form`).classList.remove("hidden");
      }
    });
  });

  document.getElementById("employee-login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiJson("/api/auth/employee/login", {
        method: "POST",
        body: {
          identifier: document.getElementById("emp-login-id").value,
          password: document.getElementById("emp-login-password").value,
        },
      });
      e.target.reset();
      showToast(res.message, "success");
      await enterAuthenticatedView(res.user);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("employee-register-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiJson("/api/auth/employee/register", {
        method: "POST",
        body: {
          employee_code: document.getElementById("reg-emp-code").value,
          full_name: document.getElementById("reg-full-name").value,
          email: document.getElementById("reg-email").value,
          department: document.getElementById("reg-department").value,
          role: document.getElementById("reg-role").value,
          password: document.getElementById("reg-password").value,
        },
      });
      e.target.reset();
      showToast(res.message, "success");
      document.querySelector('[data-auth-tab="employee-login"]').click();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("admin-setup-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const password = document.getElementById("setup-admin-password").value;
    const confirm = document.getElementById("setup-admin-confirm").value;
    if (password !== confirm) {
      showToast("Passwords do not match.", "error");
      return;
    }
    try {
      const res = await apiJson("/api/auth/admin/setup", {
        method: "POST",
        body: {
          username: document.getElementById("setup-admin-user").value,
          full_name: document.getElementById("setup-admin-name").value,
          email: document.getElementById("setup-admin-email").value,
          password,
        },
      });
      e.target.reset();
      needsAdminSetup = false;
      showToast(res.message, "success");
      await enterAuthenticatedView(res.user);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("admin-login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiJson("/api/auth/admin/login", {
        method: "POST",
        body: {
          username: document.getElementById("admin-login-user").value,
          password: document.getElementById("admin-login-password").value,
        },
      });
      e.target.reset();
      showToast(res.message, "success");
      await enterAuthenticatedView(res.user);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("admin-logout-btn").addEventListener("click", handleLogout);
  document.getElementById("emp-logout-btn").addEventListener("click", handleLogout);
}

function toggleAdminSetupOrLogin() {
  const setupForm = document.getElementById("admin-setup-form");
  const loginForm = document.getElementById("admin-login-form");
  if (needsAdminSetup) {
    setupForm.classList.remove("hidden");
    loginForm.classList.add("hidden");
  } else {
    setupForm.classList.add("hidden");
    loginForm.classList.remove("hidden");
  }
}

function initSectionNavigation() {
  const links = document.querySelectorAll(".section-link");
  links.forEach((link) => {
    link.addEventListener("click", () => {
      links.forEach((l) => l.classList.remove("active"));
      link.classList.add("active");
    });
  });
}

async function bootstrapSession() {
  try {
    const res = await apiJson("/api/auth/session");
    needsAdminSetup = Boolean(res.needs_admin_setup);
    if (res.authenticated && res.user) {
      await enterAuthenticatedView(res.user);
    } else {
      showAuthScreen();
    }
  } catch (_err) {
    showAuthScreen();
  }
}

function showAuthScreen() {
  currentUser = null;
  document.getElementById("admin-shell").classList.add("hidden");
  document.getElementById("employee-shell").classList.add("hidden");
  document.getElementById("auth-view").classList.remove("hidden");

  if (needsAdminSetup) {
    document.querySelector('[data-auth-tab="admin-login"]').click();
  } else {
    toggleAdminSetupOrLogin();
  }
}

async function enterAuthenticatedView(user) {
  currentUser = user;
  document.getElementById("auth-view").classList.add("hidden");

  if (user.role === "admin") {
    document.getElementById("employee-shell").classList.add("hidden");
    document.getElementById("admin-shell").classList.remove("hidden");
    document.getElementById("admin-display-name").textContent = user.full_name;
    await refreshAllAdminSections();
  } else {
    document.getElementById("admin-shell").classList.add("hidden");
    document.getElementById("employee-shell").classList.remove("hidden");
    await refreshEmployeePortal(user);
  }
}

async function handleLogout() {
  try {
    await apiJson("/api/auth/logout", { method: "POST" });
  } catch (_err) {
    // Ignore logout errors
  }
  const status = await apiJson("/api/auth/setup-status").catch(() => ({ needs_admin_setup: false }));
  needsAdminSetup = Boolean(status.needs_admin_setup);
  showAuthScreen();
  showToast("Signed out.");
}

async function refreshHeaderMetrics() {
  if (!currentUser || currentUser.role !== "admin") return;
  try {
    const data = await apiJson("/api/management/overview");
    document.getElementById("hdr-employees").textContent = data.approved_employees;
    document.getElementById("hdr-pending").textContent = data.pending_registrations;
    document.getElementById("hdr-files").textContent = data.total_files;
    document.getElementById("hdr-extra").textContent = data.extra_count;
    document.getElementById("hdr-missing").textContent = data.missing_count;

    const pendingWrap = document.getElementById("hdr-pending-wrap");
    if (data.pending_registrations > 0) {
      pendingWrap.classList.add("attention");
    } else {
      pendingWrap.classList.remove("attention");
    }
  } catch (_err) {
    // Ignore transient header refresh error
  }
}

async function refreshAllAdminSections() {
  if (!currentUser || currentUser.role !== "admin") return;
  await refreshManagementData();
  await Promise.all([
    refreshHeaderMetrics(),
    populateAuditFilters().then(refreshAuditAnalysis),
    refreshImpactSection(),
    refreshChangeHistory(),
  ]);
}

async function onSendAuditProposalToImpact(proposal) {
  stageProposedChange(proposal);
  document.getElementById("sec-impact").scrollIntoView({ behavior: "smooth" });
  await runImpactPreview();
  showToast("Proposal staged in Impact Assessment.", "info");
}
