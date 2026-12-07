"""Matplotlib visualization for Bipartite Graph Impact Analysis."""

import io
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.lines as mlines
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt


def select_department_subgraph(
    employees: list[dict[str, Any]],
    files: list[dict[str, Any]],
    simulation: dict[str, Any],
    department: str | None = None,
) -> dict[str, Any]:
    """
    Select vertices and edges for the department-wise bipartite graph filter without
    altering the underlying permission simulation.

    When department is specified:
    - V_employee: every approved active employee in that department (including isolated nodes).
    - V_document: every document in that department (including isolated nodes) plus any
      Public document having an Actual Permission (current or proposed) edge with an
      employee in that department.
    - Edges: strictly Actual Permission = 1 edges between the selected V_employee and V_document.
    """
    emp_map = {e["id"]: e for e in employees}
    file_map = {f["id"]: f for f in files}

    added_edges = {tuple(e) for e in simulation["edges"]["added"]}
    removed_edges = {tuple(e) for e in simulation["edges"]["removed"]}
    unchanged_edges = {tuple(e) for e in simulation["edges"]["unchanged"]}
    all_edges = unchanged_edges | removed_edges | added_edges

    dept_norm = (department or "").strip().lower()
    if dept_norm:
        vis_emp_ids = {
            e["id"]
            for e in employees
            if (e.get("department") or "").strip().lower() == dept_norm
        }
        dept_file_ids = {
            f["id"]
            for f in files
            if (f.get("department") or "").strip().lower() == dept_norm
        }
        public_file_ids = {
            f["id"]
            for f in files
            if (f.get("category") or "").strip().lower() == "public"
        }
        connected_public_file_ids = {
            f_id
            for (u_id, f_id) in all_edges
            if u_id in vis_emp_ids and f_id in public_file_ids
        }
        vis_file_ids = dept_file_ids | connected_public_file_ids
    else:
        vis_emp_ids = set(emp_map.keys())
        vis_file_ids = set(file_map.keys())

    vis_unchanged = {(u, f) for (u, f) in unchanged_edges if u in vis_emp_ids and f in vis_file_ids}
    vis_added = {(u, f) for (u, f) in added_edges if u in vis_emp_ids and f in vis_file_ids}
    vis_removed = {(u, f) for (u, f) in removed_edges if u in vis_emp_ids and f in vis_file_ids}

    vis_emps = sorted(
        [emp_map[u] for u in vis_emp_ids if u in emp_map],
        key=lambda e: (e["department"], e["employee_code"]),
    )
    vis_files = sorted(
        [file_map[f] for f in vis_file_ids if f in file_map],
        key=lambda f: (f["department"], f["file_code"]),
    )

    return {
        "employees": vis_emps,
        "files": vis_files,
        "emp_ids": vis_emp_ids,
        "file_ids": vis_file_ids,
        "unchanged_edges": vis_unchanged,
        "added_edges": vis_added,
        "removed_edges": vis_removed,
        "current_edges": vis_unchanged | vis_removed,
        "proposed_edges": vis_unchanged | vis_added,
    }


def render_impact_graph_png(
    employees: list[dict[str, Any]],
    files: list[dict[str, Any]],
    simulation: dict[str, Any],
    department: str | None = None,
) -> bytes:
    """
    Render a side-by-side comparison of the Current Bipartite Graph G = (V, E)
    and the Proposed Bipartite Graph G' = (V, E'), filtered by department when provided.
    Edges strictly represent Actual Permission = 1.
    """
    subgraph = select_department_subgraph(employees, files, simulation, department=department)
    vis_emps = subgraph["employees"]
    vis_files = subgraph["files"]
    vis_unchanged = subgraph["unchanged_edges"]
    added_edges = subgraph["added_edges"]
    removed_edges = subgraph["removed_edges"]
    current_edges = subgraph["current_edges"]
    proposed_edges = subgraph["proposed_edges"]

    affected_emp_ids = {e["employee_id"] for e in simulation["affected_employees"]} & subgraph["emp_ids"]
    affected_file_ids = {f["file_id"] for f in simulation["affected_files"]} & subgraph["file_ids"]

    max_nodes = max(len(vis_emps), len(vis_files), 1)
    fig_height = max(4.6, min(10.5, 1.5 + max_nodes * 0.68))
    fig, (ax_curr, ax_prop) = plt.subplots(1, 2, figsize=(13.2, fig_height), dpi=140)
    fig.patch.set_facecolor("#ffffff")

    try:
        if not vis_emps and not vis_files:
            for ax in (ax_curr, ax_prop):
                ax.set_facecolor("#f8fafc")
                ax.axis("off")
            empty_msg = (
                f"No approved employees or documents found for {department}."
                if department
                else "Add approved employees and documents to generate the bipartite graph."
            )
            ax_curr.text(
                0.5,
                0.5,
                empty_msg,
                ha="center",
                va="center",
                fontsize=10.5,
                color="#475569",
                transform=ax_curr.transAxes,
            )
            buf = io.BytesIO()
            fig.savefig(buf, format="png", bbox_inches="tight")
            buf.seek(0)
            return buf.getvalue()

        def spread_y(count: int) -> list[float]:
            if count == 1:
                return [0.5]
            step = 0.80 / (count - 1)
            return [0.90 - i * step for i in range(count)]

        emp_pos = {emp["id"]: (0.24, y) for emp, y in zip(vis_emps, spread_y(len(vis_emps)))}
        file_pos = {doc["id"]: (0.76, y) for doc, y in zip(vis_files, spread_y(len(vis_files)))}

        def draw_bipartite_panel(ax: Any, title: str, mode: str) -> None:
            ax.set_facecolor("#f8fafc")
            edges_to_draw = current_edges if mode == "current" else proposed_edges

            # Unchanged or current edges
            for u_id, f_id in sorted(edges_to_draw):
                if u_id not in emp_pos or f_id not in file_pos:
                    continue
                if mode == "current" and (u_id, f_id) not in vis_unchanged and (u_id, f_id) not in removed_edges:
                    continue
                if mode == "proposed" and (u_id, f_id) in added_edges:
                    continue
                x1, y1 = emp_pos[u_id]
                x2, y2 = file_pos[f_id]
                is_will_remove = mode == "current" and (u_id, f_id) in removed_edges
                ax.plot(
                    [x1, x2],
                    [y1, y2],
                    color="#d97706" if is_will_remove else "#64748b",
                    linewidth=2.0 if is_will_remove else 1.5,
                    alpha=0.9 if is_will_remove else 0.72,
                    zorder=1,
                )

            if mode == "proposed":
                for u_id, f_id in sorted(removed_edges):
                    if u_id in emp_pos and f_id in file_pos:
                        x1, y1 = emp_pos[u_id]
                        x2, y2 = file_pos[f_id]
                        ax.plot([x1, x2], [y1, y2], color="#dc2626", lw=2.1, ls="--", zorder=2)
                for u_id, f_id in sorted(added_edges):
                    if u_id in emp_pos and f_id in file_pos:
                        x1, y1 = emp_pos[u_id]
                        x2, y2 = file_pos[f_id]
                        ax.plot([x1, x2], [y1, y2], color="#16a34a", lw=2.4, zorder=2)

            # Employee vertices
            for emp in vis_emps:
                u_id = emp["id"]
                x, y = emp_pos[u_id]
                highlighted = mode == "proposed" and u_id in affected_emp_ids
                ax.scatter(
                    [x],
                    [y],
                    s=280 if highlighted else 210,
                    color="#2563eb" if highlighted else "#e2e8f0",
                    edgecolors="#1d4ed8" if highlighted else "#475569",
                    linewidths=1.8 if highlighted else 1.1,
                    marker="o",
                    zorder=4,
                )
                suffix = " [AFFECTED]" if highlighted else ""
                ax.text(
                    x - 0.035,
                    y,
                    f"{emp['employee_code']}\n{emp['full_name']}{suffix}",
                    ha="right",
                    va="center",
                    fontsize=7.8,
                    fontweight="bold" if highlighted else "normal",
                    color="#0f172a",
                )

            # Document vertices
            for doc in vis_files:
                f_id = doc["id"]
                x, y = file_pos[f_id]
                highlighted = mode == "proposed" and f_id in affected_file_ids
                ax.scatter(
                    [x],
                    [y],
                    s=280 if highlighted else 210,
                    color="#f59e0b" if highlighted else "#f1f5f9",
                    edgecolors="#b45309" if highlighted else "#475569",
                    linewidths=1.8 if highlighted else 1.1,
                    marker="s",
                    zorder=4,
                )
                ax.text(
                    x + 0.035,
                    y,
                    f"{doc['file_code']}\n{doc['title']}",
                    ha="left",
                    va="center",
                    fontsize=7.8,
                    fontweight="bold" if highlighted else "normal",
                    color="#0f172a",
                )

            ax.text(0.24, 0.98, "V_employee", ha="center", va="top", fontsize=9, fontweight="bold", color="#334155")
            ax.text(0.76, 0.98, "V_document", ha="center", va="top", fontsize=9, fontweight="bold", color="#334155")
            ax.set_xlim(-0.26, 1.26)
            ax.set_ylim(0.02, 1.02)
            ax.set_title(title, fontsize=10.5, fontweight="bold", color="#0f172a", pad=8)
            ax.axis("off")

        dept_prefix = f"{department} · " if department else ""
        draw_bipartite_panel(ax_curr, f"Current Graph G = (V, E)  [{dept_prefix}|E| = {len(current_edges)}]", "current")
        draw_bipartite_panel(ax_prop, f"Proposed Graph G' = (V, E')  [{dept_prefix}|E'| = {len(proposed_edges)}]", "proposed")

        legend_items = [
            mlines.Line2D([], [], color="#64748b", lw=1.6, label="Existing Actual Access (A=1)"),
            mlines.Line2D([], [], color="#16a34a", lw=2.3, label="Proposed Grant (0→1)"),
            mlines.Line2D([], [], color="#dc2626", lw=2.0, ls="--", label="Proposed Revoke (1→0)"),
            mpatches.Patch(facecolor="#2563eb", edgecolor="#1d4ed8", label="Directly Affected Employee"),
            mpatches.Patch(facecolor="#f59e0b", edgecolor="#b45309", label="Target Document"),
        ]
        fig.legend(
            handles=legend_items,
            loc="lower center",
            ncol=5,
            frameon=True,
            facecolor="#ffffff",
            edgecolor="#cbd5e1",
            fontsize=8,
            bbox_to_anchor=(0.5, -0.02),
        )

        plt.tight_layout(rect=[0, 0.06, 1, 1])
        buf = io.BytesIO()
        fig.savefig(buf, format="png", bbox_inches="tight")
        buf.seek(0)
        return buf.getvalue()
    finally:
        plt.close(fig)
