"""File readers for tabular exports. Provider adapters need verified examples."""
import csv
import json
from html.parser import HTMLParser
import io
from collections.abc import Callable
from datetime import datetime
from xml.etree.ElementTree import iterparse
from pathlib import Path
from threading import Lock
from zipfile import ZipFile

import openpyxl

Table = list[list[str]]
Reader = Callable[[bytes], dict[str, Table]]
PDF_LOCK = Lock()


class FormatError(ValueError):
    pass


def bounded(rows, *, allow_empty: bool = False) -> Table:
    result = []
    cells = 0
    for row in rows:
        cells += len(row)
        if len(row) > 150 or len(result) >= 50000 or cells > 1000000:
            raise FormatError("Table exceeds 50,000 rows, 150 columns or one million cells.")
        result.append(["" if v is None else v.isoformat() if isinstance(v, datetime)
                       else str(v) for v in row])
    if not result and not allow_empty:
        raise FormatError("No rows found.")
    return result


def csv_tables(data: bytes) -> dict[str, Table]:
    text = data.decode("utf-8-sig")
    try:
        delimiter = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|").delimiter
    except csv.Error:
        delimiter = ","
    return {"CSV": bounded(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True))}


def excel_rows(sheet, archive: ZipFile, numeric_cells=None):
    """Keep numeric tokens exactly as stored, before Excel reader float conversion."""
    numeric = {}
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with archive.open(sheet._worksheet_path) as xml:
        for _, element in iterparse(xml):
            if element.tag == ns + "c":
                if element.get("t", "n") == "n" and element.find(ns + "f") is None:
                    numeric[element.get("r")] = element.findtext(ns + "v")
                element.clear()
            elif element.tag == ns + "row":
                element.clear()
    for row in sheet.rows:
        result = []
        for cell in row:
            value = cell.value
            if isinstance(value, (float, int)) and not isinstance(value, bool):
                if numeric_cells is not None:
                    numeric_cells.add((sheet.title, cell.row, cell.column))
                value = numeric.get(cell.coordinate)
                if value is None:
                    raise FormatError("Missing original numeric cell. Try a CSV export.")
            elif isinstance(value, datetime) and not any(
                token in cell.number_format.lower() for token in ("h", "s")
            ) and value.time() == datetime.min.time():
                value = value.date()
            result.append(value)
        yield result


def excel_tables(data: bytes, *, numeric_cells=None) -> dict[str, Table]:
    with ZipFile(io.BytesIO(data)) as archive:
        if sum(i.file_size for i in archive.infolist()) > 50_000_000:
            raise FormatError("Expanded workbook exceeds 50 MB.")
    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, keep_links=False)
    try:
        tables = {}
        for sheet in book.worksheets:
            if (sheet.max_column or 0) > 150 or (sheet.max_row or 0) > 50000:
                raise FormatError("Worksheet exceeds table limits.")
            sheet.reset_dimensions()
            with ZipFile(io.BytesIO(data)) as archive:
                tables[sheet.title] = bounded(excel_rows(sheet, archive, numeric_cells), allow_empty=True)
        return tables
    finally:
        book.close()


def json_tables(data):
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise FormatError("Duplicate JSON keys.")
        return dict(pairs)

    obj = json.loads(data.decode("utf-8-sig"), parse_int=str, parse_float=str, object_pairs_hook=unique)
    groups = {"Records":obj} if isinstance(obj,list) else obj
    if not isinstance(groups,dict):
        raise FormatError("Expected an array or named arrays of records.")
    result = {}
    for name, records in groups.items():
        if not isinstance(records,list) or not records or not all(isinstance(r,dict) for r in records):
            raise FormatError("Use nonempty arrays of flat records.")
        keys = list(dict.fromkeys(k for row in records for k in row))
        if len(keys)>150 or any(isinstance(v,(dict,list)) for r in records for v in r.values()):
            raise FormatError("Nested or oversized JSON table.")
        result[name] = [keys]+bounded(([r.get(k) for k in keys] for r in records))
    return result


class TableHTML(HTMLParser):
    """Read literal cells only, without loading URLs or running scripts."""
    def __init__(self):
        super().__init__()
        self.groups = {}
        self.table = self.row = self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag=="table":
            if self.table is not None:
                raise FormatError("Nested tables need manual conversion.")
            self.table = []
        elif self.table is not None:
            if tag=="tr":
                if self.row is not None:
                    raise FormatError("Incomplete HTML row.")
                self.row = []
            elif tag in ("td","th"):
                if self.row is None or self.cell is not None or any(k in ("rowspan","colspan") and v!="1" for k,v in attrs):
                    raise FormatError("Invalid or merged HTML cells.")
                self.cell = []

    def handle_data(self, value):
        if self.cell is not None:
            self.cell.append(value)

    def handle_endtag(self, tag):
        if self.table is None:
            return
        if tag in ("td","th") and self.cell is not None:
            self.row.append(" ".join(self.cell).strip())
            self.cell = None
        elif tag=="tr" and self.row is not None:
            if self.cell is not None:
                raise FormatError("Incomplete HTML cell.")
            self.table.append(self.row)
            self.row = None
        elif tag=="table":
            if self.row is not None:
                raise FormatError("Incomplete HTML row.")
            self.groups[f"Table {len(self.groups)+1}"] = bounded(self.table)
            self.table = None


def html_tables(data):
    parser = TableHTML()
    parser.feed(data.decode("utf-8-sig"))
    parser.close()
    if parser.table is not None:
        raise FormatError("Incomplete HTML table.")
    return parser.groups


class PDFTables(dict):
    """Page number for every merged logical grid row, including the header."""


def _ocr_grid(page):
    """Only accept unambiguous delimited text from local OCR, pending human review."""
    if not page.get_images() or page.rect.width * page.rect.height > 2_000_000:
        raise FormatError("No supported scan found. Use a searchable PDF.")
    try:
        textpage = page.get_textpage_ocr(language="eng", dpi=240, full=True)
        lines = [v.strip() for v in page.get_text("text", textpage=textpage).splitlines() if v.strip()]
    except (RuntimeError, OSError, ValueError):
        raise FormatError("Local OCR unavailable. Install Tesseract English data or supply a searchable PDF.") from None
    for delimiter in ("|", "\t", ";"):
        cells = [[c.strip() for c in row] for row in csv.reader(lines, delimiter=delimiter)]
        if len(cells)>1 and len(cells[0])>=3 and all(len(r)==len(cells[0]) for r in cells):
            return cells
    raise FormatError("Local OCR could not isolate a consistent table. Review the scan.")


def pdf_tables(data: bytes) -> dict[str, Table]:
    """Require one consistent, text-based table per page. Never infer free-form rows."""
    import pymupdf

    rows, pages, scanned = [], [], []
    with PDF_LOCK, pymupdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass or len(doc) > 100:
            raise FormatError("Use an unlocked text PDF of at most 100 pages.")
        for page in doc:
            if not page.get_text().strip():
                table = _ocr_grid(page)
                if rows and table[0]!=rows[0]:
                    raise FormatError("Inconsistent OCR headers.")
                values = table[1:] if rows else table
                rows.extend(values)
                pages.extend([page.number+1]*len(values))
                scanned.append(page.number+1)
                continue
            found = page.find_tables().tables
            if len(found) != 1:
                raise FormatError(f"Page {page.number + 1} needs one table. Try CSV or XLSX.")
            # Table.extract can reorder punctuation in dates and decimal amounts.
            # Read original words using their centers to avoid clipping descenders.
            words = page.get_text("words", sort=True)
            if len(words) > 5000 or len(found[0].cells) > 3000:
                raise FormatError("PDF page too dense. Export a CSV or XLSX instead.")
            table = []
            remaining = set(range(len(words)))
            for row in found[0].rows:
                cells = []
                for rect in row.cells:
                    if rect is None:
                        cells.append("")
                        continue
                    x0, y0, x1, y1 = rect
                    indices = [i for i in sorted(remaining)
                               if x0 <= (words[i][0] + words[i][2]) / 2 < x1
                               and y0 <= (words[i][1] + words[i][3]) / 2 < y1]
                    cells.append(" ".join(words[i][4] for i in indices))
                    remaining.difference_update(indices)
                table.append(cells)
            if not table or remaining:
                raise FormatError(f"Page {page.number + 1} has text outside the table. Try CSV or XLSX.")
            # Some PyMuPDF builds return both edges of a ruled separator
            # as a narrow empty column. Retain every cell containing text.
            keep = [i for i,rect in enumerate(found[0].rows[0].cells)
                    if not rect or rect[2]-rect[0] > 3 or any(r[i] for r in table)]
            table = [[r[i] for i in keep] for r in table]
            if rows and table[0] != rows[0]:
                raise FormatError("PDF page headers differ. Review the original.")
            values = table[1:] if rows else table
            rows.extend(values)
            pages.extend([page.number+1]*len(values))
    tables = PDFTables({"PDF table": bounded(rows)})
    tables.pages = pages
    tables.scanned = scanned
    return tables


READERS: dict[str, Reader] = {".csv": csv_tables, ".xlsx": excel_tables, ".pdf": pdf_tables, ".json": json_tables, ".html": html_tables}
ADAPTERS: dict[tuple[str, str], Reader] = {}


def read_tables(provider: str, filename: str, data: bytes, *, plans=None, ask_pdf=False) -> dict[str, Table]:
    suffix = Path(filename).suffix.lower()
    from .exports import google_activity, navi_pdf

    reader = ADAPTERS.get((provider, suffix)) or {
        ("Google Pay", ".html"): html_tables if b"<table" in data.lower() and b"outer-cell" not in data else google_activity,
        ("Navi", ".pdf"): navi_pdf,
    }.get((provider, suffix), READERS.get(suffix))
    if reader is None:
        raise FormatError("Unsupported provider or format.")
    try:
        if suffix == ".pdf" and reader is pdf_tables:
            from .pdf_layout import payment_tables
            tables = payment_tables(data, plans, ask_pdf, provider=provider)
            if tables is not None:
                return tables
        tables = reader(data)
    except (UnicodeError, csv.Error) as exc:
        raise FormatError("Use UTF-8 CSV and check delimiters and quoting.") from exc
    except FormatError:
        raise
    except Exception as exc:
        raise FormatError("Unreadable, damaged or encrypted file. Use an unlocked export.") from exc
    if not tables:
        raise FormatError("No tables found.")
    return tables
