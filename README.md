# AccessIQ

**A Smart File Access Management and Permission Impact Analysis System for Organizations Using Set Theory, Boolean Logic and Graph Theory.**

## Technology Stack

- **Frontend:** HTML5, CSS3, JavaScript (Inter typeface)
- **Backend:** Python 3, Flask
- **Database:** SQLite (`accessiq.db`)
- **Visualizations:** Matplotlib (`Agg` backend)
- **Document Storage & Preview:** Local server storage (`uploads/`), inline PDF streaming, LibreOffice conversion (when installed), and `reportlab` OOXML-to-PDF preview for `.docx`, `.xlsx`, and `.pptx` with original-file download fallback

## Setup & Running Locally

### 1. Install Dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Initialize the Database

Initialize `accessiq.db` from `db/schema.sql`:

```powershell
python -c "from db import init_db; init_db()"
```

### 3. Create the First Administrator Account Securely

Choose either option (no default password is ever hardcoded):

- **Option A — Terminal CLI:**
  ```powershell
  python init_admin.py
  ```
- **Option B — Browser First-Time Setup:** Start the server (`python app.py`), open `http://127.0.0.1:5000`, and complete the **Initial Administrator Setup** form shown on first launch. Once the first administrator exists, the setup endpoint locks permanently.

### 4. Run Automated Tests

```powershell
python -m unittest discover -s tests -v
```

### 5. Run AccessIQ Locally

```powershell
python app.py
```

Open `http://127.0.0.1:5000` in your browser.
