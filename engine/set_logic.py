"""Set Theory and Boolean Logic permission auditing engine."""

from collections import defaultdict
from typing import Any


def classify_pair_boolean(actual_val: int, expected_val: int) -> dict[str, Any]:
    """
    Evaluate a single binary (Actual, Expected) pair using Boolean Logic.

    Rules:
      Extra   = A ∧ ¬E             (A=1, E=0)
      Missing = ¬A ∧ E             (A=0, E=1)
      Match   = (A ∧ E) ∨ (¬A ∧ ¬E) (A=1,E=1 or A=0,E=0)
    """
    a_bool = bool(actual_val)
    e_bool = bool(expected_val)

    is_extra = a_bool and (not e_bool)
    is_missing = (not a_bool) and e_bool
    is_match = (a_bool and e_bool) or ((not a_bool) and (not e_bool))

    if is_extra:
        label = "Extra"
        bool_expr = "A ∧ ¬E = 1"
    elif is_missing:
        label = "Missing"
        bool_expr = "¬A ∧ E = 1"
    else:
        label = "Match"
        if a_bool and e_bool:
            bool_expr = "A ∧ E = 1"
        else:
            bool_expr = "¬A ∧ ¬E = 1"

    return {
        "classification": label,
        "is_extra": is_extra,
        "is_missing": is_missing,
        "is_match": is_match,
        "boolean_expression": bool_expr,
    }


def evaluate_permissions(
    employees: list[dict[str, Any]],
    files: list[dict[str, Any]],
    actual_pairs: set[tuple[int, int]],
    expected_pairs: set[tuple[int, int]],
    *,
    status_filter: str | None = None,
) -> dict[str, Any]:
    """
    Compare actual permissions (A) and expected permissions (E) over universal set U.

    Set Theory (relative to U = V_employee × V_document):
      A       = {(u, f) ∈ U | Actual(u, f) = 1}
      E       = {(u, f) ∈ U | Expected(u, f) = 1}
      Aᶜ      = U − A
      Eᶜ      = U − E
      Extra   = A − E
      Missing = E − A
      Match   = (A ∩ E) ∪ (Aᶜ ∩ Eᶜ)

    Boolean Logic (per pair):
      Extra   = A ∧ ¬E
      Missing = ¬A ∧ E
      Match   = (A ∧ E) ∨ (¬A ∧ ¬E)
    """
    emp_map = {e["id"]: e for e in employees}
    file_map = {f["id"]: f for f in files}

    U = {(u_id, f_id) for u_id in emp_map for f_id in file_map}
    A = actual_pairs & U
    E = expected_pairs & U
    A_comp = U - A
    E_comp = U - E

    extra_set = A - E
    missing_set = E - A
    match_both_1_set = A & E
    match_both_0_set = A_comp & E_comp
    match_set = match_both_1_set | match_both_0_set

    total_u = len(U)

    dept_stats: dict[str, dict[str, int]] = defaultdict(
        lambda: {"match": 0, "extra": 0, "missing": 0, "match_1_1": 0, "match_0_0": 0}
    )

    normalized_filter = (status_filter or "ALL").strip().upper()
    rows: list[dict[str, Any]] = []
    equivalence_verified = True

    sorted_employees = sorted(employees, key=lambda item: (item["department"], item["employee_code"]))
    sorted_files = sorted(files, key=lambda item: (item["department"], item["file_code"]))

    for emp in sorted_employees:
        u_id = emp["id"]
        dept = emp["department"]
        for doc in sorted_files:
            f_id = doc["id"]
            pair = (u_id, f_id)
            a_val = 1 if pair in A else 0
            e_val = 1 if pair in E else 0

            # 1) Set Theory classification
            in_extra_set = pair in extra_set
            in_missing_set = pair in missing_set
            in_match_set = pair in match_set

            if in_extra_set:
                set_class = "Extra"
                set_expr = "A − E"
            elif in_missing_set:
                set_class = "Missing"
                set_expr = "E − A"
            elif pair in match_both_1_set:
                set_class = "Match"
                set_expr = "A ∩ E"
            else:
                set_class = "Match"
                set_expr = "Aᶜ ∩ Eᶜ"

            # 2) Boolean Logic classification
            bool_eval = classify_pair_boolean(a_val, e_val)

            # Verify exact equivalence between Set Theory and Boolean Logic
            if not (
                in_extra_set == bool_eval["is_extra"]
                and in_missing_set == bool_eval["is_missing"]
                and in_match_set == bool_eval["is_match"]
                and set_class == bool_eval["classification"]
            ):
                equivalence_verified = False

            if set_class == "Extra":
                dept_stats[dept]["extra"] += 1
            elif set_class == "Missing":
                dept_stats[dept]["missing"] += 1
            else:
                dept_stats[dept]["match"] += 1
                if a_val == 1:
                    dept_stats[dept]["match_1_1"] += 1
                else:
                    dept_stats[dept]["match_0_0"] += 1

            row_cat = set_class.upper()
            if normalized_filter not in ("", "ALL") and row_cat != normalized_filter:
                continue

            rows.append(
                {
                    "employee_id": u_id,
                    "employee_code": emp["employee_code"],
                    "employee_name": emp["full_name"],
                    "employee_department": emp["department"],
                    "file_id": f_id,
                    "file_code": doc["file_code"],
                    "file_title": doc["title"],
                    "file_department": doc["department"],
                    "category": doc.get("category", "Department-wise"),
                    "actual": a_val,
                    "expected": e_val,
                    "classification": set_class,
                    "is_extra": bool_eval["is_extra"],
                    "is_missing": bool_eval["is_missing"],
                    "is_match": bool_eval["is_match"],
                    "set_expression": set_expr,
                    "boolean_expression": bool_eval["boolean_expression"],
                }
            )

    department_breakdown = [
        {"department": dept, **counts}
        for dept, counts in sorted(dept_stats.items(), key=lambda kv: kv[0])
    ]

    return {
        "summary": {
            "employee_count": len(employees),
            "file_count": len(files),
            "universal_count": total_u,
            "actual_count": len(A),
            "expected_count": len(E),
            "extra_count": len(extra_set),
            "missing_count": len(missing_set),
            "match_count": len(match_set),
            "match_both_1_count": len(match_both_1_set),
            "match_both_0_count": len(match_both_0_set),
            "equivalence_verified": equivalence_verified,
        },
        "sets": {
            "A": sorted(list(A)),
            "E": sorted(list(E)),
            "extra_A_minus_E": sorted(list(extra_set)),
            "missing_E_minus_A": sorted(list(missing_set)),
            "match_A_intersect_E_union_Ac_intersect_Ec": sorted(list(match_set)),
            "match_both_1": sorted(list(match_both_1_set)),
            "match_both_0": sorted(list(match_both_0_set)),
        },
        "department_breakdown": department_breakdown,
        "rows": rows,
    }
