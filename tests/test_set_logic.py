"""Unit tests verifying Set Theory and Boolean Logic equivalence on all 4 binary combinations."""

import unittest

from engine.set_logic import classify_pair_boolean, evaluate_permissions


class TestSetAndBooleanLogic(unittest.TestCase):
    def setUp(self):
        self.employees = [
            {"id": 1, "employee_code": "EMP001", "full_name": "Alice", "department": "Finance"},
            {"id": 2, "employee_code": "EMP002", "full_name": "Bob", "department": "Engineering"},
        ]
        self.files = [
            {"id": 10, "file_code": "DOC001", "title": "Budget", "department": "Finance", "category": "Department-wise"},
            {"id": 20, "file_code": "DOC002", "title": "Architecture", "department": "Engineering", "category": "Department-wise"},
        ]

    def test_all_four_binary_combinations_and_equivalence(self):
        # (1, 10): Actual=1, Expected=1 -> Match ((A ∩ E))
        # (1, 20): Actual=1, Expected=0 -> Extra (A - E, A ∧ ¬E)
        # (2, 20): Actual=0, Expected=1 -> Missing (E - A, ¬A ∧ E)
        # (2, 10): Actual=0, Expected=0 -> Match ((Aᶜ ∩ Eᶜ))
        actual = {(1, 10), (1, 20)}
        expected = {(1, 10), (2, 20)}

        res = evaluate_permissions(self.employees, self.files, actual, expected)
        summary = res["summary"]

        self.assertEqual(summary["universal_count"], 4)
        self.assertEqual(summary["extra_count"], 1)
        self.assertEqual(summary["missing_count"], 1)
        self.assertEqual(summary["match_count"], 2)
        self.assertEqual(summary["match_both_1_count"], 1)
        self.assertEqual(summary["match_both_0_count"], 1)
        self.assertNotIn("match_rate_pct", summary)
        self.assertTrue(summary["equivalence_verified"])

        self.assertEqual(res["sets"]["extra_A_minus_E"], [(1, 20)])
        self.assertEqual(res["sets"]["missing_E_minus_A"], [(2, 20)])
        self.assertEqual(res["sets"]["match_A_intersect_E_union_Ac_intersect_Ec"], [(1, 10), (2, 10)])

        expected_classifications = {
            (1, 10): "Match",
            (1, 20): "Extra",
            (2, 20): "Missing",
            (2, 10): "Match",
        }
        expected_expressions = {
            (1, 10): ("A ∩ E", "A ∧ E = 1"),
            (1, 20): ("A − E", "A ∧ ¬E = 1"),
            (2, 20): ("E − A", "¬A ∧ E = 1"),
            (2, 10): ("Aᶜ ∩ Eᶜ", "¬A ∧ ¬E = 1"),
        }
        for row in res["rows"]:
            pair = (row["employee_id"], row["file_id"])
            self.assertEqual(row["classification"], expected_classifications[pair])
            exp_set, exp_bool = expected_expressions[pair]
            self.assertEqual(row["set_expression"], exp_set)
            self.assertEqual(row["boolean_expression"], exp_bool)
            bool_only = classify_pair_boolean(row["actual"], row["expected"])
            self.assertEqual(row["classification"], bool_only["classification"])
            self.assertEqual(bool_only["boolean_expression"], exp_bool)


if __name__ == "__main__":
    unittest.main()
