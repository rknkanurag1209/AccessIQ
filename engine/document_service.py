"""Document upload validation, preservation, and PDF preview generation."""

from pathlib import Path
import re
import shutil
import subprocess
import uuid
import xml.etree.ElementTree as ET
import zipfile

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}

FORMAT_LABELS: dict[str, str] = {
    ".pdf": "PDF Document",
    ".doc": "Word Document (.doc)",
    ".docx": "Word Document (.docx)",
    ".xls": "Excel Spreadsheet (.xls)",
    ".xlsx": "Excel Spreadsheet (.xlsx)",
    ".ppt": "PowerPoint Presentation (.ppt)",
    ".pptx": "PowerPoint Presentation (.pptx)",
}

OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def find_libreoffice_binary() -> str | None:
    """Locate LibreOffice headless binary if installed on the host."""
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    candidates = [
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        "/usr/bin/soffice",
        "/usr/bin/libreoffice",
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    ]
    for path in candidates:
        if Path(path).is_file():
            return path
    return None


def validate_and_save_upload(
    file_storage: FileStorage | None,
    upload_root: Path,
) -> dict[str, object]:
    """Validate an uploaded file's extension and signature, and preserve the original on disk."""
    if file_storage is None or not file_storage.filename:
        raise ValueError("Please select a document file to upload.")

    original_filename = Path(file_storage.filename).name
    safe_name = secure_filename(original_filename)
    if not safe_name:
        raise ValueError("Invalid file name.")

    ext = Path(original_filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(
            "Unsupported file format. Allowed formats: .pdf, .doc, .docx, .xls, .xlsx, .ppt, .pptx."
        )

    originals_dir = upload_root / "originals"
    previews_dir = upload_root / "previews"
    originals_dir.mkdir(parents=True, exist_ok=True)
    previews_dir.mkdir(parents=True, exist_ok=True)

    stored_filename = f"{uuid.uuid4().hex}_{safe_name}"
    dest_path = originals_dir / stored_filename
    file_storage.save(dest_path)

    file_size = dest_path.stat().st_size
    if file_size == 0:
        dest_path.unlink(missing_ok=True)
        raise ValueError("Uploaded file is empty.")

    try:
        _validate_file_signature(dest_path, ext)
    except ValueError:
        dest_path.unlink(missing_ok=True)
        raise

    return {
        "original_filename": original_filename,
        "stored_filename": stored_filename,
        "file_extension": ext,
        "file_size": file_size,
        "mime_type": ALLOWED_EXTENSIONS[ext],
    }


def _validate_file_signature(file_path: Path, ext: str) -> None:
    """Verify basic file header matches the declared document extension."""
    header = file_path.read_bytes()[:16]
    if ext == ".pdf":
        if not header.startswith(b"%PDF-"):
            raise ValueError("File content does not match a valid PDF header (%PDF-).")
    elif ext in (".docx", ".xlsx", ".pptx"):
        if not zipfile.is_zipfile(file_path):
            raise ValueError(
                f"File content is not a valid OpenXML archive for {ext}."
            )
    elif ext in (".doc", ".xls", ".ppt"):
        is_ole2 = header.startswith(OLE2_MAGIC)
        is_rtf = ext == ".doc" and header.lstrip().startswith(b"{\\rtf")
        is_zip = zipfile.is_zipfile(file_path)
        if not (is_ole2 or is_rtf or is_zip):
            raise ValueError(
                f"File content does not match a valid legacy Office signature for {ext}."
            )


def get_original_file_path(upload_root: Path, stored_filename: str) -> Path:
    """Return the safe path to the preserved original uploaded file."""
    return (upload_root / "originals" / Path(stored_filename).name).resolve()


def delete_stored_files(upload_root: Path, stored_filename: str) -> None:
    """Remove both the preserved original file and any cached PDF preview."""
    original = get_original_file_path(upload_root, stored_filename)
    original.unlink(missing_ok=True)
    preview = upload_root / "previews" / f"{Path(stored_filename).stem}.pdf"
    preview.unlink(missing_ok=True)


def ensure_preview_pdf(
    upload_root: Path,
    stored_filename: str,
    file_extension: str,
    title: str,
) -> tuple[Path | None, str | None]:
    """
    Produce or locate an in-browser PDF preview for a stored document.
    Returns (pdf_path, unavailable_reason).
    """
    ext = file_extension.lower()
    original_path = get_original_file_path(upload_root, stored_filename)
    if not original_path.is_file():
        return None, "Original document file could not be found on disk."

    if ext == ".pdf":
        return original_path, None

    previews_dir = upload_root / "previews"
    previews_dir.mkdir(parents=True, exist_ok=True)
    cached_pdf = previews_dir / f"{Path(stored_filename).stem}.pdf"
    if cached_pdf.is_file() and cached_pdf.stat().st_size > 0:
        return cached_pdf, None

    soffice = find_libreoffice_binary()
    if soffice:
        converted = _convert_with_libreoffice(soffice, original_path, previews_dir, cached_pdf)
        if converted:
            return converted, None

    if ext in (".docx", ".xlsx", ".pptx"):
        try:
            _render_ooxml_preview_pdf(original_path, cached_pdf, ext, title)
            return cached_pdf, None
        except Exception as exc:
            cached_pdf.unlink(missing_ok=True)
            return None, f"Could not generate preview for {ext}: {exc}"

    return (
        None,
        f"In-browser PDF preview for legacy {ext} files requires LibreOffice. Use Download Original to open the file.",
    )


def _convert_with_libreoffice(
    soffice_bin: str,
    original_path: Path,
    previews_dir: Path,
    target_pdf: Path,
) -> Path | None:
    """Convert an Office file to PDF using LibreOffice headless mode."""
    try:
        result = subprocess.run(
            [
                soffice_bin,
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(previews_dir),
                str(original_path),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        generated = previews_dir / f"{original_path.stem}.pdf"
        if result.returncode == 0 and generated.is_file():
            if generated != target_pdf:
                generated.replace(target_pdf)
            return target_pdf
    except Exception:
        return None
    return None


def _xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _render_ooxml_preview_pdf(
    source_path: Path,
    output_pdf: Path,
    ext: str,
    title: str,
) -> None:
    """Render a structured PDF preview from .docx, .xlsx, or .pptx XML contents."""
    styles = getSampleStyleSheet()
    heading_style = ParagraphStyle(
        "AccessIQHeading",
        parent=styles["Heading2"],
        spaceAfter=8,
        textColor=colors.HexColor("#1e293b"),
    )
    sub_style = ParagraphStyle(
        "AccessIQSub",
        parent=styles["Heading3"],
        spaceBefore=10,
        spaceAfter=4,
        textColor=colors.HexColor("#2563eb"),
    )
    body_style = ParagraphStyle(
        "AccessIQBody",
        parent=styles["BodyText"],
        fontSize=10,
        leading=14,
        spaceAfter=6,
    )

    story: list[object] = [
        Paragraph(_xml_escape(title), heading_style),
        Paragraph(
            _xml_escape(f"AccessIQ Document Preview ({FORMAT_LABELS.get(ext, ext)})"),
            styles["Italic"],
        ),
        Spacer(1, 12),
    ]

    with zipfile.ZipFile(source_path, "r") as zf:
        if ext == ".docx":
            _append_docx_story(zf, story, body_style)
        elif ext == ".xlsx":
            _append_xlsx_story(zf, story, sub_style, body_style)
        elif ext == ".pptx":
            _append_pptx_story(zf, story, sub_style, body_style)

    if len(story) <= 3:
        story.append(Paragraph("No extractable text content found in this document.", body_style))

    doc = SimpleDocTemplate(
        str(output_pdf),
        pagesize=LETTER,
        leftMargin=48,
        rightMargin=48,
        topMargin=48,
        bottomMargin=48,
    )
    doc.build(story)


def _append_docx_story(
    zf: zipfile.ZipFile,
    story: list[object],
    body_style: ParagraphStyle,
) -> None:
    if "word/document.xml" not in zf.namelist():
        return
    root = ET.fromstring(zf.read("word/document.xml"))
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    body = root.find("w:body", ns)
    if body is None:
        return

    for child in body:
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            texts = [t.text for t in child.findall(".//w:t", ns) if t.text]
            line = "".join(texts).strip()
            if line:
                story.append(Paragraph(_xml_escape(line), body_style))
        elif tag == "tbl":
            rows_data: list[list[str]] = []
            for tr in child.findall("w:tr", ns):
                row_cells: list[str] = []
                for tc in tr.findall("w:tc", ns):
                    cell_text = " ".join(
                        t.text.strip() for t in tc.findall(".//w:t", ns) if t.text and t.text.strip()
                    )
                    row_cells.append(cell_text or " ")
                if row_cells:
                    rows_data.append(row_cells)
            if rows_data:
                story.append(_build_styled_table(rows_data))
                story.append(Spacer(1, 10))


def _append_xlsx_story(
    zf: zipfile.ZipFile,
    story: list[object],
    sub_style: ParagraphStyle,
    body_style: ParagraphStyle,
) -> None:
    shared_strings: list[str] = []
    if "xl/sharedStrings.xml" in zf.namelist():
        ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
        for si in ss_root:
            text_parts = [elem.text or "" for elem in si.iter() if elem.tag.endswith("}t")]
            shared_strings.append("".join(text_parts))

    sheet_names: list[str] = []
    if "xl/workbook.xml" in zf.namelist():
        wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
        for sheet_elem in wb_root.iter():
            if sheet_elem.tag.endswith("}sheet"):
                sheet_names.append(sheet_elem.attrib.get("name", "Sheet"))

    sheet_files = sorted(
        [n for n in zf.namelist() if re.match(r"^xl/worksheets/sheet\d+\.xml$", n)],
        key=lambda name: int(re.findall(r"\d+", name)[0]),
    )

    for idx, sheet_file in enumerate(sheet_files):
        sheet_title = sheet_names[idx] if idx < len(sheet_names) else f"Sheet {idx + 1}"
        story.append(Paragraph(_xml_escape(f"Worksheet: {sheet_title}"), sub_style))
        root = ET.fromstring(zf.read(sheet_file))
        rows_data: list[list[str]] = []
        for row_elem in root.iter():
            if not row_elem.tag.endswith("}row"):
                continue
            row_values: list[str] = []
            for cell in row_elem:
                if not cell.tag.endswith("}c"):
                    continue
                cell_type = cell.attrib.get("t", "")
                val_text = ""
                for child in cell:
                    if child.tag.endswith("}v") and child.text is not None:
                        if cell_type == "s":
                            try:
                                val_text = shared_strings[int(child.text)]
                            except (ValueError, IndexError):
                                val_text = child.text
                        else:
                            val_text = child.text
                    elif child.tag.endswith("}is"):
                        val_text = "".join(
                            t.text or "" for t in child.iter() if t.tag.endswith("}t")
                        )
                row_values.append(val_text)
            if any(v.strip() for v in row_values):
                rows_data.append(row_values[:10])
            if len(rows_data) >= 50:
                break

        if rows_data:
            max_cols = max(len(r) for r in rows_data)
            normalized = [r + [""] * (max_cols - len(r)) for r in rows_data]
            story.append(_build_styled_table(normalized))
            story.append(Spacer(1, 10))
        else:
            story.append(Paragraph("(Empty worksheet)", body_style))


def _append_pptx_story(
    zf: zipfile.ZipFile,
    story: list[object],
    sub_style: ParagraphStyle,
    body_style: ParagraphStyle,
) -> None:
    slide_files = sorted(
        [n for n in zf.namelist() if re.match(r"^ppt/slides/slide\d+\.xml$", n)],
        key=lambda name: int(re.findall(r"\d+", name)[0]),
    )
    for idx, slide_file in enumerate(slide_files, start=1):
        story.append(Paragraph(f"Slide {idx}", sub_style))
        root = ET.fromstring(zf.read(slide_file))
        ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
        lines_added = 0
        for p_elem in root.findall(".//a:p", ns):
            text = "".join(t.text or "" for t in p_elem.findall(".//a:t", ns)).strip()
            if text:
                story.append(Paragraph(_xml_escape(f"• {text}"), body_style))
                lines_added += 1
        if lines_added == 0:
            story.append(Paragraph("(No text on slide)", body_style))
        story.append(Spacer(1, 6))


def _build_styled_table(rows_data: list[list[str]]) -> Table:
    table = Table(rows_data, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return table
