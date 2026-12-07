"""Unit tests for Bipartite Graph Theory impact analysis."""

import unittest

from engine.graph_engine import simulate_permission_impact
from engine.visualizer import render_impact_graph_png, select_department_subgraph


class TestGraphImpactEngine(unittest.TestCase):
    def setUp(self):
        self.employees = [
            {"id": 1, "employee_code": "EMP001", "full_name": "Alice", "department": "Finance", "role": "Analyst"},
            {"id": 2, "employee_code": "EMP002", "full_name": "Bob", "department": "Finance", "role": "Manager"},
            {"id": 3, "employee_code": "EMP003", "full_name": "Charlie", "department": "HR", "role": "Specialist"},
        ]
        self.files = [
            {"id": 10, "file_code": "DOC001", "title": "Payroll", "department": "Finance", "category": "Department-wise"},
            {"id": 20, "file_code": "DOC002", "title": "Handbook", "department": "HR", "category": "Public"},
        ]

    def test_shared_file_users_are_not_marked_affected(self):
        actual = {(1, 10), (2, 10), (3, 20)}
        expected = {(2, 10), (3, 20)}

        sim = simulate_permission_impact(
            self.employees,
            self.files,
            actual,
            expected,
            [
                {"employee_id": 1, "file_id": 10, "permission_type": "ACTUAL", "new_value": 0},
                {"employee_id": 3, "file_id": 10, "permission_type": "ACTUAL", "new_value": 1},
            ],
        )

        affected_ids = {e["employee_id"] for e in sim["affected_employees"]}
        self.assertEqual(affected_ids, {1, 3})
        self.assertNotIn(2, affected_ids)
        self.assertEqual(sim["graph_metrics"]["added_edges_count"], 1)
        self.assertEqual(sim["graph_metrics"]["removed_edges_count"], 1)
        self.assertEqual(sim["affected_files"][0]["unchanged_co_access_users"], 1)

    def test_expected_permission_change_does_not_modify_graph_edges(self):
        actual = {(1, 10)}
        expected = set()

        sim = simulate_permission_impact(
            self.employees,
            self.files,
            actual,
            expected,
            [
                {"employee_id": 1, "file_id": 10, "permission_type": "EXPECTED", "new_value": 1},
            ],
        )
        self.assertEqual(sim["graph_metrics"]["edges_before"], 1)
        self.assertEqual(sim["graph_metrics"]["edges_after"], 1)
        self.assertEqual(sim["graph_metrics"]["added_edges_count"], 0)
        self.assertEqual(sim["graph_metrics"]["removed_edges_count"], 0)
        self.assertEqual(sim["graph_metrics"]["affected_employees_count"], 0)
        self.assertEqual(sim["audit_comparison"]["before"]["extra_count"], 1)
        self.assertEqual(sim["audit_comparison"]["after"]["extra_count"], 0)
        self.assertEqual(sim["effective_changes"][0]["before_classification"], "Extra")
        self.assertEqual(sim["effective_changes"][0]["after_classification"], "Match")
        self.assertEqual(sim["effective_changes"][0]["edge_effect"], "UNCHANGED")

    def test_department_wise_graph_filter_and_public_documents(self):
        employees = [
            {"id": 1, "employee_code": "EMP001", "full_name": "Alice", "department": "Finance", "role": "Analyst"},
            {"id": 2, "employee_code": "EMP002", "full_name": "Bob", "department": "Finance", "role": "Auditor"},  # isolated
            {"id": 3, "employee_code": "EMP003", "full_name": "Charlie", "department": "Engineering", "role": "Dev"},
            {"id": 4, "employee_code": "EMP004", "full_name": "Dana", "department": "Engineering", "role": "QA"},  # isolated
        ]
        files = [
            {"id": 10, "file_code": "DOC001", "title": "Finance Audit", "department": "Finance", "category": "Department-wise"},
            {"id": 11, "file_code": "DOC002", "title": "Tax Ledger", "department": "Finance", "category": "Department-wise"},  # isolated
            {"id": 20, "file_code": "DOC003", "title": "Tech Spec", "department": "Engineering", "category": "Department-wise"},
            {"id": 30, "file_code": "DOC004", "title": "Company Handbook", "department": "HR", "category": "Public"},  # Public with A=1 for EMP001
            {"id": 31, "file_code": "DOC005", "title": "Holiday Calendar", "department": "HR", "category": "Public"},  # Public with A=0 for all
        ]
        # EMP001 accesses DOC001 (Finance) and DOC004 (HR Public).
        # EMP003 accesses DOC003 (Engineering).
        # EMP002, EMP004, DOC002, DOC005 have no edges.
        actual = {(1, 10), (1, 30), (3, 20)}
        expected = {(1, 10), (2, 10), (2, 11), (1, 30), (2, 30), (3, 30), (4, 30), (1, 31), (2, 31), (3, 31), (4, 31), (3, 20), (4, 20)}

        # Propose: revoke (1, 10) and grant (2, 11) in Finance; grant (4, 30) in Engineering
        sim = simulate_permission_impact(
            employees,
            files,
            actual,
            expected,
            [
                {"employee_id": 1, "file_id": 10, "permission_type": "ACTUAL", "new_value": 0},
                {"employee_id": 2, "file_id": 11, "permission_type": "ACTUAL", "new_value": 1},
                {"employee_id": 4, "file_id": 30, "permission_type": "ACTUAL", "new_value": 1},
            ],
        )

        # Scenario 1, 3, 4, 5, 6, 7 for Finance
        fin = select_department_subgraph(employees, files, sim, department="Finance")
        self.assertEqual([e["employee_code"] for e in fin["employees"]], ["EMP001", "EMP002"])
        # Includes Finance docs (DOC001, DOC002 isolated) + connected Public DOC004 (HR), excludes Engineering DOC003 & unconnected Public DOC005
        self.assertEqual([f["file_code"] for f in fin["files"]], ["DOC001", "DOC002", "DOC004"])
        self.assertEqual(fin["current_edges"], {(1, 10), (1, 30)})
        self.assertEqual(fin["proposed_edges"], {(1, 30), (2, 11)})
        self.assertEqual(fin["added_edges"], {(2, 11)})
        self.assertEqual(fin["removed_edges"], {(1, 10)})

        # Scenario 2, 3, 4, 5, 6, 7 for Engineering
        eng = select_department_subgraph(employees, files, sim, department="Engineering")
        self.assertEqual([e["employee_code"] for e in eng["employees"]], ["EMP003", "EMP004"])
        # DOC004 (HR Public) becomes connected to EMP004 in proposed graph so it appears in Engineering view
        self.assertEqual([f["file_code"] for f in eng["files"]], ["DOC003", "DOC004"])
        self.assertEqual(eng["current_edges"], {(3, 20)})
        self.assertEqual(eng["proposed_edges"], {(3, 20), (4, 30)})
        self.assertEqual(eng["added_edges"], {(4, 30)})
        self.assertEqual(eng["removed_edges"], set())

        # Scenario 8: rendering both departments produces valid PNGs without mutating simulation
        fin_png = render_impact_graph_png(employees, files, sim, department="Finance")
        eng_png = render_impact_graph_png(employees, files, sim, department="Engineering")
        self.assertTrue(fin_png.startswith(b"\x89PNG"))
        self.assertTrue(eng_png.startswith(b"\x89PNG"))
        self.assertEqual(sim["graph_metrics"]["edges_before"], 3)
        self.assertEqual(sim["graph_metrics"]["edges_after"], 4)


if __name__ == "__main__":
    unittest.main()
