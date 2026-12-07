"""Comprehensive end-to-end integration tests covering all 16 AccessIQ verification criteria."""

import io
from pathlib import Path
import tempfile
import unittest
import zipfile

from reportlab.pdfgen import canvas

from app import create_app


def make_pdf_bytes(text: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 720, text)
    c.save()
    return buf.getvalue()


def make_docx_bytes(text: str) -> bytes:
    buf = io.BytesIO()
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body>"
        "</w:document>"
    )
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", doc_xml)
    return buf.getvalue()


def make_xlsx_bytes(cell_text: str) -> bytes:
    buf = io.BytesIO()
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheets><sheet name="Summary" sheetId="1" r:id="rId1" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/></sheets>'
        "</workbook>"
    )
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>{cell_text}</t></is></c></row></sheetData>'
        "</worksheet>"
    )
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def make_pptx_bytes(slide_text: str) -> bytes:
    buf = io.BytesIO()
    slide_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        f"<p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>{slide_text}</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld>"
        "</p:sld>"
    )
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("ppt/slides/slide1.xml", slide_xml)
    return buf.getvalue()


def make_ole2_stub_bytes() -> bytes:
    return b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64


class TestAccessIQIntegration(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        root = Path(self.tmpdir.name)
        self.app = create_app(
            db_path=root / "test_accessiq.db",
            upload_folder=root / "uploads",
            secret_key="test-secret",
        )
        self.app.config["TESTING"] = True
        self.admin_client = self.app.test_client()
        self.emp_client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_static_frontend_assets_and_first_time_setup_state(self):
        for path in (
            "/",
            "/static/css/styles.css",
            "/static/js/app.js",
            "/static/js/api.js",
            "/static/js/management.js",
            "/static/js/auditing.js",
            "/static/js/impact.js",
            "/static/js/employee.js",
        ):
            with self.admin_client.get(path) as res:
                self.assertEqual(res.status_code, 200, f"Failed to load {path}")

        session_res = self.admin_client.get("/api/auth/session").get_json()
        self.assertFalse(session_res["authenticated"])
        self.assertTrue(session_res["needs_admin_setup"])

    def test_full_end_to_end_workflow(self):
        # 1. First-time administrator setup (no hardcoded default credentials)
        setup_res = self.admin_client.post(
            "/api/auth/admin/setup",
            json={
                "username": "chiefadmin",
                "full_name": "Chief Administrator",
                "email": "chief@accessiq.local",
                "password": "StrongPassword!99",
            },
        )
        self.assertEqual(setup_res.status_code, 201)

        # Second setup attempt must be refused (403)
        second_setup = self.admin_client.post(
            "/api/auth/admin/setup",
            json={
                "username": "attacker",
                "full_name": "Attacker",
                "email": "a@b.com",
                "password": "StrongPassword!99",
            },
        )
        self.assertEqual(second_setup.status_code, 403)

        # Logout and test admin login (invalid password -> 401, valid -> 200)
        self.admin_client.post("/api/auth/logout")
        bad_login = self.admin_client.post(
            "/api/auth/admin/login",
            json={"username": "chiefadmin", "password": "wrong"},
        )
        self.assertEqual(bad_login.status_code, 401)
        good_login = self.admin_client.post(
            "/api/auth/admin/login",
            json={"username": "chiefadmin", "password": "StrongPassword!99"},
        )
        self.assertEqual(good_login.status_code, 200)

        # 2. Employee registration, rejection, and approval
        reg_pending = self.emp_client.post(
            "/api/auth/employee/register",
            json={
                "employee_code": "EMP101",
                "full_name": "Jane Doe",
                "email": "jane@org.local",
                "department": "Finance",
                "role": "Analyst",
                "password": "Password123",
            },
        )
        self.assertEqual(reg_pending.status_code, 201)
        emp1_id = reg_pending.get_json()["employee_id"]

        reg_reject = self.emp_client.post(
            "/api/auth/employee/register",
            json={
                "employee_code": "EMP999",
                "full_name": "Rejected User",
                "email": "rej@org.local",
                "department": "Sales",
                "role": "Temp",
                "password": "Password123",
            },
        )
        self.assertEqual(reg_reject.status_code, 201)
        emp_rej_id = reg_reject.get_json()["employee_id"]

        # Pending login must fail (403)
        self.assertEqual(
            self.emp_client.post(
                "/api/auth/employee/login",
                json={"identifier": "EMP101", "password": "Password123"},
            ).status_code,
            403,
        )

        # Reject EMP999 and approve EMP101
        self.assertEqual(
            self.admin_client.post(
                f"/api/management/employees/{emp_rej_id}/status",
                json={"status": "REJECTED"},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.emp_client.post(
                "/api/auth/employee/login",
                json={"identifier": "EMP999", "password": "Password123"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.admin_client.post(
                f"/api/management/employees/{emp1_id}/status",
                json={"status": "APPROVED"},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.emp_client.post(
                "/api/auth/employee/login",
                json={"identifier": "EMP101", "password": "Password123"},
            ).status_code,
            200,
        )

        # Employee blocked from admin routes (403)
        self.assertEqual(self.emp_client.get("/api/management/employees").status_code, 403)
        self.assertEqual(self.emp_client.get("/api/audit/analyze").status_code, 403)
        self.assertEqual(self.emp_client.post("/api/impact/simulate", json={"changes": []}).status_code, 403)

        # Admin adds EMP102, edits EMP102, and deletes EMP999
        emp2_res = self.admin_client.post(
            "/api/management/employees",
            json={
                "employee_code": "EMP102",
                "full_name": "Mark Smith",
                "email": "mark@org.local",
                "department": "Engineering",
                "role": "Engineer",
                "password": "Password123",
            },
        )
        self.assertEqual(emp2_res.status_code, 201)
        emp2_id = emp2_res.get_json()["id"]

        self.assertEqual(
            self.admin_client.put(
                f"/api/management/employees/{emp2_id}",
                json={
                    "employee_code": "EMP102",
                    "full_name": "Mark Smith",
                    "email": "mark@org.local",
                    "department": "Engineering",
                    "role": "Senior Engineer",
                    "is_active": 1,
                },
            ).status_code,
            200,
        )
        self.assertEqual(
            self.admin_client.delete(f"/api/management/employees/{emp_rej_id}").status_code,
            200,
        )

        # 3. Document uploads across all 4 formats + invalid upload rejection + metadata edit
        bad_upload = self.admin_client.post(
            "/api/management/files",
            data={
                "file_code": "BAD01",
                "title": "Invalid",
                "department": "IT",
                "document": (io.BytesIO(b"alert(1)"), "script.js"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(bad_upload.status_code, 400)

        formats = [
            ("DOC_PDF", "Quarterly Report", "Department-wise", "Finance", "report.pdf", make_pdf_bytes("AccessIQ PDF")),
            ("DOC_DOCX", "Policy Manual", "Public", "HR", "manual.docx", make_docx_bytes("AccessIQ Word")),
            ("DOC_XLSX", "Budget Sheet", "Department-wise", "Finance", "budget.xlsx", make_xlsx_bytes("Revenue 2026")),
            ("DOC_PPTX", "Board Deck", "Department-wise", "Executive", "deck.pptx", make_pptx_bytes("Roadmap")),
            ("DOC_DOC", "Legacy Memo", "Department-wise", "Finance", "legacy.doc", make_ole2_stub_bytes()),
        ]
        file_ids = {}
        for code, title, cat, dept, fname, payload in formats:
            up = self.admin_client.post(
                "/api/management/files",
                data={
                    "file_code": code,
                    "title": title,
                    "category": cat,
                    "department": dept,
                    "document": (io.BytesIO(payload), fname),
                },
                content_type="multipart/form-data",
            )
            self.assertEqual(up.status_code, 201)
            file_ids[code] = up.get_json()["id"]

        # Reject invalid category (e.g. old Sensitivity values)
        bad_cat = self.admin_client.post(
            "/api/management/files",
            data={
                "file_code": "BAD_CAT",
                "title": "Secret",
                "category": "Confidential",
                "department": "Finance",
                "document": (io.BytesIO(make_pdf_bytes("x")), "secret.pdf"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(bad_cat.status_code, 400)

        # Edit document metadata (preserving category)
        self.assertEqual(
            self.admin_client.put(
                f"/api/management/files/{file_ids['DOC_PDF']}",
                json={
                    "file_code": "DOC_PDF",
                    "title": "Q4 Quarterly Report",
                    "category": "Department-wise",
                    "department": "Finance",
                },
            ).status_code,
            200,
        )

        # 4. Automatic Expected Permission + manual Expected edit rejected (400) + backend employee protection
        self.assertEqual(
            self.admin_client.put(
                "/api/management/permissions/expected",
                json={"employee_id": emp1_id, "file_id": file_ids["DOC_PDF"], "has_access": 0},
            ).status_code,
            400,
        )
        # Expected=1 (automatic Finance==Finance) & Actual=0 -> Employee MUST get 403 on preview and download
        self.assertEqual(self.emp_client.get(f"/api/documents/{file_ids['DOC_PDF']}/preview").status_code, 403)
        self.assertEqual(self.emp_client.get(f"/api/documents/{file_ids['DOC_PDF']}/download").status_code, 403)

        # Check automatic Expected set for Public (DOC_DOCX -> E=1 for both EMP101 and EMP102)
        # and Department-wise (EMP101 Finance -> DOC_PDF, DOC_XLSX, DOC_DOC; EMP102 Engineering -> none of these 5)
        perm_state = self.admin_client.get("/api/management/permissions").get_json()
        expected_pairs = {(u, f) for u, f in perm_state["expected_pairs"]}
        self.assertEqual(
            expected_pairs,
            {
                (emp1_id, file_ids["DOC_PDF"]),
                (emp1_id, file_ids["DOC_DOCX"]),
                (emp1_id, file_ids["DOC_XLSX"]),
                (emp1_id, file_ids["DOC_DOC"]),
                (emp2_id, file_ids["DOC_DOCX"]),
            },
        )
        # Selecting Public did NOT automatically change Actual Permission
        self.assertEqual(perm_state["actual_pairs"], [])

        # Grant Actual access to EMP101 on all 5 docs (DOC_PPTX is Executive -> E=0 so Extra; other 4 are Match)
        for code in ("DOC_PDF", "DOC_DOCX", "DOC_XLSX", "DOC_PPTX", "DOC_DOC"):
            self.admin_client.put(
                "/api/management/permissions/actual",
                json={"employee_id": emp1_id, "file_id": file_ids[code], "has_access": 1},
            )

        # Verify employee document library & previews/downloads
        emp_docs = self.emp_client.get("/api/employee/documents").get_json()["documents"]
        self.assertEqual(len(emp_docs), 5)

        for code in ("DOC_PDF", "DOC_DOCX", "DOC_XLSX", "DOC_PPTX"):
            with self.emp_client.get(f"/api/documents/{file_ids[code]}/preview") as prev:
                self.assertEqual(prev.status_code, 200)
                self.assertEqual(prev.mimetype, "application/pdf")
                self.assertTrue(prev.data.startswith(b"%PDF-"))

        with self.emp_client.get(f"/api/documents/{file_ids['DOC_DOC']}/download") as dl:
            self.assertEqual(dl.status_code, 200)

        # 5. Audit verification: 2 employees * 5 files = 10 pairs in U
        # A = {(emp1, all 5)} (5 pairs)
        # E = {(emp1, PDF/DOCX/XLSX/DOC), (emp2, DOCX)} (5 pairs)
        # Match (1=1): 4, Match (0=0): 4 -> Match = 8, Extra = 1 (emp1, PPTX), Missing = 1 (emp2, DOCX)
        audit = self.admin_client.get("/api/audit/analyze").get_json()
        self.assertEqual(audit["summary"]["universal_count"], 10)
        self.assertEqual(audit["summary"]["match_count"], 8)
        self.assertEqual(audit["summary"]["match_both_1_count"], 4)
        self.assertEqual(audit["summary"]["match_both_0_count"], 4)
        self.assertEqual(audit["summary"]["extra_count"], 1)
        self.assertEqual(audit["summary"]["missing_count"], 1)
        self.assertTrue(audit["summary"]["equivalence_verified"])

        # Audit chart route was removed; audit analysis remains active
        self.assertEqual(self.admin_client.get("/api/audit/chart.png").status_code, 404)

        # 6. Manual EXPECTED change in Impact Assessment must be blocked (400)
        exp_proposal = [
            {"employee_id": emp1_id, "file_id": file_ids["DOC_PPTX"], "permission_type": "EXPECTED", "new_value": 1}
        ]
        self.assertEqual(
            self.admin_client.post("/api/impact/simulate", json={"changes": exp_proposal}).status_code,
            400,
        )

        # 7. Impact Assessment: Actual permission changes update graph edges and revoke/grant access
        act_proposal = [
            {"employee_id": emp1_id, "file_id": file_ids["DOC_DOC"], "permission_type": "ACTUAL", "new_value": 0},
            {"employee_id": emp2_id, "file_id": file_ids["DOC_XLSX"], "permission_type": "ACTUAL", "new_value": 1},
        ]
        act_sim = self.admin_client.post("/api/impact/simulate", json={"changes": act_proposal}).get_json()
        self.assertEqual(act_sim["graph_metrics"]["affected_employees_count"], 2)
        self.assertEqual(act_sim["graph_metrics"]["edges_before"], 5)
        self.assertEqual(act_sim["graph_metrics"]["edges_after"], 5)
        self.assertEqual(act_sim["graph_metrics"]["added_edges_count"], 1)
        self.assertEqual(act_sim["graph_metrics"]["removed_edges_count"], 1)

        for dept in ("Finance", "Engineering"):
            graph_res = self.admin_client.post("/api/impact/graph.png", json={"changes": act_proposal, "department": dept})
            self.assertEqual(graph_res.status_code, 200)
            self.assertTrue(graph_res.data.startswith(b"\x89PNG"))

        self.assertEqual(
            self.admin_client.post("/api/impact/commit", json={"changes": act_proposal, "note": "Audit remediation"}).status_code,
            200,
        )

        # EMP101 can no longer access DOC_DOC
        self.assertEqual(self.emp_client.get(f"/api/documents/{file_ids['DOC_DOC']}/download").status_code, 403)

        # 8. Bulk action "Grant Access to All Employees" on Public document (DOC_DOCX)
        self.assertEqual(self.emp_client.post(f"/api/management/files/{file_ids['DOC_DOCX']}/grant-all").status_code, 403)
        self.assertEqual(self.admin_client.post(f"/api/management/files/{file_ids['DOC_PDF']}/grant-all").status_code, 400)
        grant_all = self.admin_client.post(f"/api/management/files/{file_ids['DOC_DOCX']}/grant-all")
        self.assertEqual(grant_all.status_code, 200)
        self.assertEqual(grant_all.get_json()["granted_count"], 1)  # emp2 gained access (emp1 already had it)

        # 9. Recalculate Expected Permission when employee department or document Category/department changes
        # Change DOC_PPTX (Executive -> Public): Expected=1 for both EMP101 and EMP102, Actual preserved
        self.assertEqual(
            self.admin_client.put(
                f"/api/management/files/{file_ids['DOC_PPTX']}",
                json={"file_code": "DOC_PPTX", "title": "Board Deck", "category": "Public", "department": "Executive"},
            ).status_code,
            200,
        )
        # Change EMP102 department from Engineering to Finance -> Expected becomes 1 on Finance DOC_PDF/XLSX/DOC
        self.assertEqual(
            self.admin_client.put(
                f"/api/management/employees/{emp2_id}",
                json={
                    "employee_code": "EMP102",
                    "full_name": "Mark Smith",
                    "email": "mark@org.local",
                    "department": "Finance",
                    "role": "Senior Engineer",
                    "is_active": 1,
                },
            ).status_code,
            200,
        )
        recalc_perms = self.admin_client.get("/api/management/permissions").get_json()
        recalc_expected = {(u, f) for u, f in recalc_perms["expected_pairs"]}
        self.assertIn((emp2_id, file_ids["DOC_PDF"]), recalc_expected)
        self.assertIn((emp2_id, file_ids["DOC_PPTX"]), recalc_expected)

        # Match Rate completely removed from overview & audit responses
        overview = self.admin_client.get("/api/management/overview").get_json()
        self.assertNotIn("match_rate_pct", overview)
        audit_after = self.admin_client.get("/api/audit/analyze").get_json()
        self.assertNotIn("match_rate_pct", audit_after["summary"])

        # Structured history logs present; Clear History restricted to admins & preserves all other data
        history = self.admin_client.get("/api/impact/logs").get_json()["history"]
        self.assertGreaterEqual(len(history), 3)
        self.assertIn("permission_type", history[0])
        self.assertIn("previous_value", history[0])
        self.assertIn("new_value", history[0])
        self.assertIn("changed_at", history[0])

        # Employee must be blocked from clearing history
        self.assertEqual(self.emp_client.delete("/api/impact/logs").status_code, 403)

        # Admin clears history and verifies permissions, employees, documents, and audit remain intact
        perms_before_clear = self.admin_client.get("/api/management/permissions").get_json()
        clear_res = self.admin_client.delete("/api/impact/logs")
        self.assertEqual(clear_res.status_code, 200)
        self.assertEqual(self.admin_client.get("/api/impact/logs").get_json()["history"], [])
        perms_after_clear = self.admin_client.get("/api/management/permissions").get_json()
        self.assertEqual(perms_before_clear["actual_pairs"], perms_after_clear["actual_pairs"])
        self.assertEqual(perms_before_clear["expected_pairs"], perms_after_clear["expected_pairs"])
        self.assertEqual(len(perms_before_clear["employees"]), len(perms_after_clear["employees"]))
        self.assertEqual(len(perms_before_clear["files"]), len(perms_after_clear["files"]))

        # Applying a new permission change after clearing records a new history entry (does not auto-clear)
        self.assertEqual(
            self.admin_client.put(
                "/api/management/permissions/actual",
                json={"employee_id": emp2_id, "file_id": file_ids["DOC_PDF"], "has_access": 1},
            ).status_code,
            200,
        )
        new_hist = self.admin_client.get("/api/impact/logs").get_json()["history"]
        self.assertEqual(len(new_hist), 1)

        # Delete a document and verify cleanup
        self.assertEqual(self.admin_client.delete(f"/api/management/files/{file_ids['DOC_DOC']}").status_code, 200)


if __name__ == "__main__":
    unittest.main()
