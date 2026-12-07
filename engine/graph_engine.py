"""Pure-Python Bipartite Graph Theory engine for permission impact analysis."""

from collections import deque
from typing import Any

from engine.set_logic import classify_pair_boolean, evaluate_permissions


class BipartiteAccessGraph:
    """
    Undirected bipartite graph G = (V, E) representing actual file access.
      V = V_employee ∪ V_document
      E = {(employee, document) | Actual Permission = 1}
    """

    def __init__(
        self,
        employees: list[dict[str, Any]],
        files: list[dict[str, Any]],
        actual_pairs: set[tuple[int, int]],
    ) -> None:
        self.employees = {e["id"]: e for e in employees}
        self.files = {f["id"]: f for f in files}
        self.edges: set[tuple[int, int]] = {
            (u, f) for (u, f) in actual_pairs if u in self.employees and f in self.files
        }
        self.emp_adj: dict[int, set[int]] = {u: set() for u in self.employees}
        self.file_adj: dict[int, set[int]] = {f: set() for f in self.files}
        for u, f in self.edges:
            self.emp_adj[u].add(f)
            self.file_adj[f].add(u)

    def employee_degree(self, employee_id: int) -> int:
        return len(self.emp_adj.get(employee_id, set()))

    def file_degree(self, file_id: int) -> int:
        return len(self.file_adj.get(file_id, set()))

    def connected_components(self) -> list[dict[str, set[int]]]:
        """Compute connected components in the bipartite graph via BFS."""
        visited_u: set[int] = set()
        visited_f: set[int] = set()
        components: list[dict[str, set[int]]] = []

        for start_u in sorted(self.employees):
            if start_u in visited_u:
                continue
            comp_u: set[int] = set()
            comp_f: set[int] = set()
            queue: deque[tuple[str, int]] = deque([("U", start_u)])
            visited_u.add(start_u)

            while queue:
                part, node_id = queue.popleft()
                if part == "U":
                    comp_u.add(node_id)
                    for f_id in self.emp_adj[node_id]:
                        if f_id not in visited_f:
                            visited_f.add(f_id)
                            queue.append(("F", f_id))
                else:
                    comp_f.add(node_id)
                    for u_id in self.file_adj[node_id]:
                        if u_id not in visited_u:
                            visited_u.add(u_id)
                            queue.append(("U", u_id))

            components.append({"employees": comp_u, "files": comp_f})

        for start_f in sorted(self.files):
            if start_f not in visited_f:
                visited_f.add(start_f)
                components.append({"employees": set(), "files": {start_f}})

        return components


def simulate_permission_impact(
    employees: list[dict[str, Any]],
    files: list[dict[str, Any]],
    actual_pairs: set[tuple[int, int]],
    expected_pairs: set[tuple[int, int]],
    proposed_changes: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Preview proposed ACTUAL and/or EXPECTED permission changes without mutating SQLite.

    Each proposed item supports:
      {
        "employee_id": int,
        "file_id": int,
        "permission_type": "ACTUAL" | "EXPECTED",   (default "ACTUAL")
        "new_value": 0 | 1                          (also accepts "new_access")
      }

    Rules:
    - Only ACTUAL permission changes add or remove edges in the bipartite graph G.
    - EXPECTED permission changes NEVER alter ACTUAL permissions or graph edges.
    - Directly affected employees are strictly those whose ACTUAL access changes.
      Employees who merely share access to a document are never marked affected.
    """
    emp_map = {e["id"]: e for e in employees}
    file_map = {f["id"]: f for f in files}

    target_by_key: dict[tuple[int, int, str], int] = {}
    for item in proposed_changes:
        u_id = int(item["employee_id"])
        f_id = int(item["file_id"])
        perm_type = str(item.get("permission_type", "ACTUAL")).strip().upper()
        raw_val = item["new_value"] if "new_value" in item else item["new_access"]
        new_val = int(raw_val)

        if u_id not in emp_map:
            raise ValueError(f"Unknown or unapproved employee_id: {u_id}")
        if f_id not in file_map:
            raise ValueError(f"Unknown file_id: {f_id}")
        if perm_type not in ("ACTUAL", "EXPECTED"):
            raise ValueError("permission_type must be ACTUAL or EXPECTED.")
        if new_val not in (0, 1):
            raise ValueError("Permission value must be 0 or 1.")

        target_by_key[(u_id, f_id, perm_type)] = new_val

    before_graph = BipartiteAccessGraph(employees, files, actual_pairs)
    sim_actual = set(before_graph.edges)
    sim_expected = set(expected_pairs)

    # First apply all staged targets to sim_actual and sim_expected
    for (u_id, f_id, perm_type), new_val in target_by_key.items():
        target_set = sim_actual if perm_type == "ACTUAL" else sim_expected
        if new_val == 1:
            target_set.add((u_id, f_id))
        else:
            target_set.discard((u_id, f_id))

    after_graph = BipartiteAccessGraph(employees, files, sim_actual)

    effective_changes: list[dict[str, Any]] = []
    no_op_changes: list[dict[str, Any]] = []

    for (u_id, f_id, perm_type), new_val in sorted(target_by_key.items()):
        old_actual = 1 if (u_id, f_id) in before_graph.edges else 0
        new_actual = 1 if (u_id, f_id) in after_graph.edges else 0
        old_expected = 1 if (u_id, f_id) in expected_pairs else 0
        new_expected = 1 if (u_id, f_id) in sim_expected else 0

        old_val = old_actual if perm_type == "ACTUAL" else old_expected

        before_cls = classify_pair_boolean(old_actual, old_expected)["classification"]
        after_cls = classify_pair_boolean(new_actual, new_expected)["classification"]

        if old_val == new_val:
            no_op_changes.append(
                {
                    "employee_id": u_id,
                    "employee_code": emp_map[u_id]["employee_code"],
                    "employee_name": emp_map[u_id]["full_name"],
                    "file_id": f_id,
                    "file_code": file_map[f_id]["file_code"],
                    "file_title": file_map[f_id]["title"],
                    "permission_type": perm_type,
                    "previous_value": old_val,
                    "new_value": new_val,
                }
            )
            continue

        if perm_type == "ACTUAL":
            edge_effect = "ADDED" if new_val == 1 else "REMOVED"
        else:
            edge_effect = "UNCHANGED"

        effective_changes.append(
            {
                "employee_id": u_id,
                "employee_code": emp_map[u_id]["employee_code"],
                "employee_name": emp_map[u_id]["full_name"],
                "employee_department": emp_map[u_id]["department"],
                "file_id": f_id,
                "file_code": file_map[f_id]["file_code"],
                "file_title": file_map[f_id]["title"],
                "file_department": file_map[f_id]["department"],
                "category": file_map[f_id].get("category", "Department-wise"),
                "permission_type": perm_type,
                "previous_value": old_val,
                "new_value": new_val,
                "before_actual": old_actual,
                "after_actual": new_actual,
                "before_expected": old_expected,
                "after_expected": new_expected,
                "before_classification": before_cls,
                "after_classification": after_cls,
                "edge_effect": edge_effect,
            }
        )

    added_edges = sorted(after_graph.edges - before_graph.edges)
    removed_edges = sorted(before_graph.edges - after_graph.edges)
    unchanged_edges = sorted(before_graph.edges & after_graph.edges)

    # Strictly identify ONLY employees whose ACTUAL permission changes
    actual_changes_by_emp: dict[int, list[dict[str, Any]]] = {}
    changes_by_file: dict[int, list[dict[str, Any]]] = {}
    for ch in effective_changes:
        changes_by_file.setdefault(ch["file_id"], []).append(ch)
        if ch["permission_type"] == "ACTUAL":
            actual_changes_by_emp.setdefault(ch["employee_id"], []).append(ch)

    affected_employees: list[dict[str, Any]] = []
    for u_id, emp_changes in sorted(
        actual_changes_by_emp.items(), key=lambda kv: emp_map[kv[0]]["employee_code"]
    ):
        emp = emp_map[u_id]
        gained = [c for c in emp_changes if c["new_value"] == 1]
        revoked = [c for c in emp_changes if c["new_value"] == 0]
        deg_before = before_graph.employee_degree(u_id)
        deg_after = after_graph.employee_degree(u_id)
        affected_employees.append(
            {
                "employee_id": u_id,
                "employee_code": emp["employee_code"],
                "full_name": emp["full_name"],
                "department": emp["department"],
                "role": emp["role"],
                "degree_before": deg_before,
                "degree_after": deg_after,
                "degree_delta": deg_after - deg_before,
                "gained_count": len(gained),
                "revoked_count": len(revoked),
                "gained_files": [f"{c['file_code']} ({c['file_title']})" for c in gained],
                "revoked_files": [f"{c['file_code']} ({c['file_title']})" for c in revoked],
            }
        )

    affected_files: list[dict[str, Any]] = []
    for f_id, file_changes in sorted(
        changes_by_file.items(), key=lambda kv: file_map[kv[0]]["file_code"]
    ):
        doc = file_map[f_id]
        deg_before = before_graph.file_degree(f_id)
        deg_after = after_graph.file_degree(f_id)
        unchanged_shared_count = len(before_graph.file_adj[f_id] & after_graph.file_adj[f_id])
        affected_files.append(
            {
                "file_id": f_id,
                "file_code": doc["file_code"],
                "title": doc["title"],
                "department": doc["department"],
                "category": doc.get("category", "Department-wise"),
                "degree_before": deg_before,
                "degree_after": deg_after,
                "degree_delta": deg_after - deg_before,
                "unchanged_co_access_users": unchanged_shared_count,
                "changes_count": len(file_changes),
            }
        )

    components_before = before_graph.connected_components()
    components_after = after_graph.connected_components()

    alerts: list[dict[str, str]] = []
    for ch in effective_changes:
        if ch["permission_type"] == "ACTUAL":
            if ch["new_value"] == 1 and ch["employee_department"] != ch["file_department"] and ch["category"] != "Public":
                alerts.append(
                    {
                        "severity": "warning",
                        "type": "CROSS_DEPARTMENT_ACCESS",
                        "message": (
                            f"Cross-department edge added: {ch['employee_code']} "
                            f"({ch['employee_department']}) → {ch['file_code']} ({ch['file_department']})."
                        ),
                    }
                )
            if ch["after_classification"] == "Extra":
                alerts.append(
                    {
                        "severity": "danger",
                        "type": "EXTRA_ACCESS_DETECTED",
                        "message": (
                            f"Extra access (A ∧ ¬E) introduced on {ch['category']} document "
                            f"{ch['file_code']} for {ch['employee_code']}."
                        ),
                    }
                )
            if ch["after_classification"] == "Missing":
                alerts.append(
                    {
                        "severity": "warning",
                        "type": "MISSING_EXPECTED_ACCESS",
                        "message": (
                            f"Revoking actual access to {ch['file_code']} from {ch['employee_code']} "
                            f"creates Missing access (¬A ∧ E)."
                        ),
                    }
                )
        else:
            alerts.append(
                {
                    "severity": "info",
                    "type": "EXPECTED_POLICY_ONLY",
                    "message": (
                        f"Expected permission change on ({ch['employee_code']}, {ch['file_code']}): "
                        f"classification shifts {ch['before_classification']} → {ch['after_classification']} "
                        f"with zero changes to actual access or graph edges."
                    ),
                }
            )

    for af in affected_files:
        if af["degree_before"] > 0 and af["degree_after"] == 0:
            alerts.append(
                {
                    "severity": "warning",
                    "type": "NO_ACTUAL_ACCESS_USERS",
                    "message": (
                        f"Document {af['file_code']} ({af['title']}) has degree 0 in the proposed graph "
                        f"(no employee has actual access)."
                    ),
                }
            )

    audit_before = evaluate_permissions(employees, files, before_graph.edges, expected_pairs)["summary"]
    audit_after = evaluate_permissions(employees, files, after_graph.edges, sim_expected)["summary"]

    return {
        "effective_changes": effective_changes,
        "no_op_changes": no_op_changes,
        "affected_employees": affected_employees,
        "affected_files": affected_files,
        "graph_metrics": {
            "employee_vertices": len(employees),
            "file_vertices": len(files),
            "total_vertices": len(employees) + len(files),
            "edges_before": len(before_graph.edges),
            "edges_after": len(after_graph.edges),
            "added_edges_count": len(added_edges),
            "removed_edges_count": len(removed_edges),
            "unchanged_edges_count": len(unchanged_edges),
            "components_before": len(components_before),
            "components_after": len(components_after),
            "affected_employees_count": len(affected_employees),
            "affected_files_count": len(affected_files),
        },
        "edges": {
            "added": added_edges,
            "removed": removed_edges,
            "unchanged": unchanged_edges,
        },
        "audit_comparison": {
            "before": audit_before,
            "after": audit_after,
            "extra_delta": audit_after["extra_count"] - audit_before["extra_count"],
            "missing_delta": audit_after["missing_count"] - audit_before["missing_count"],
            "match_delta": audit_after["match_count"] - audit_before["match_count"],
        },
        "alerts": alerts,
    }
