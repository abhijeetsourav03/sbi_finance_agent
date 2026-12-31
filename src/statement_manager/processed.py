"""Keep tabular sources in SQLite and extracted documents alongside the provider."""
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter

from .formats import excel_rows, read_tables
from .inbox import candidates
from .pdf_layout import LayoutRequired, PaymentTables
from .providers import recognize, self_transfers
from .enrichment import movement_index
from .storage import PROVIDERS, ROOT, identity
from .normalize import Observation, paise
from .report import append

VERSION = 1
SHEET = "Normalized payments"
FIELDS = ["transaction_date", "transaction_time", "amount_paise", "direction", "counterparty",
          "merchant", "upi_reference", "narration"]
FIELDS += [k for k in Observation.model_fields if k not in FIELDS]
HEADERS = ["Amount (INR)" if k == "amount_paise" else k for k in FIELDS]


class InvalidWorkbook(ValueError):
    """A processed copy is no longer usable."""


def _encode(rows, tables=None, version=1, validation='limited'):
    book = Workbook()
    sheet = book.active
    sheet.title = SHEET
    sheet.freeze_panes = "B2"
    sheet.append(HEADERS)
    for i, key in enumerate(FIELDS, 1):
        sheet.column_dimensions[get_column_letter(i)].width = 42 if key in ("narration", "filename") else 23
    for row in rows:
        values = [row[k] for k in FIELDS]
        values[2] = Decimal(values[2])/100
        append(sheet, values, HEADERS)
        sheet.cell(sheet.max_row, 3).number_format = '"\u20b9"#,##0.00'
    sheet.auto_filter.ref = sheet.dimensions
    info = book.create_sheet("Extraction")
    info.append(["Configuration version", version])
    info.append(["Validation", validation])
    if rows:
        info.append(["Source SHA-256", rows[0]["sha256"]])
    if tables:
        raw = book.create_sheet("Source fields")
        raw.append(["Source table", "Row", "PDF page", "Original cells in source order"])
        for name, records in tables.items():
            for n, cells in enumerate(records, 1):
                page = tables.pages[n-1] if hasattr(tables, "pages") else None
                values = [name, n, page, *cells]
                append(raw, values, [""]*len(values))
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def _decode(data, item):
    # Only internal, checksum-verified workbooks enter this path. Stream the
    # expanded normalized rows without relaxing the limits for user uploads.
    book = load_workbook(BytesIO(data), read_only=True, keep_links=False)
    try:
        with ZipFile(BytesIO(data)) as source:
            if book.sheetnames[0] != SHEET:
                raise ValueError("Unexpected processed statement format.")
            return _records(excel_rows(book[SHEET], source), item)
    finally:
        book.close()


def _records(table, item):
    header = next(table, None)
    if header not in (HEADERS, [h for h in HEADERS if h != "provider_tag"]):
        raise ValueError("Unexpected processed statement columns.")
    rows = []
    for values in table:
        row = {k: v or None for k, v in zip(FIELDS[:len(header)], values, strict=True)}
        row["row_number"] = int(row["row_number"])
        row["amount_paise"] = paise(row["amount_paise"], "INR")
        record = Observation.model_validate_json(json.dumps(row))
        if (record.sha256 != item["digest"] or record.provider != item["provider"]
                or record.profile != item["profile"] or record.filename != item["filename"]):
            raise ValueError("Processed statement source mismatch.")
        rows.append(record.model_dump(mode="json"))
    return rows


def _key(item):
    return (item["digest"], item["provider"], item["profile"], item["kind"], VERSION)


def _path(archive, item, name, *, legacy=False):
    base = archive.root
    location = PROVIDERS[item["provider"]]
    if Path(name).name != name:
        raise ValueError("Invalid processed statement location.")
    folder = base / location / "processed"
    if legacy:
        base = archive.root.parent if archive.root == ROOT.resolve() else archive.root
        folder = base / "processed" / location
    dest = folder / archive.owner[:24] / identity(item["profile"])[:24] / name
    if dest.resolve() != dest or not dest.is_relative_to(base):
        raise ValueError("Processed files must remain in the local workspace.")
    return dest


def publish(db, archive, item, rows, *, tables=None, version=1, validation="limited"):
    """Publish only after re-reading and comparing every normalized value."""
    data = _encode(rows, tables, version, validation)
    if _decode(data, item) != rows:
        raise ValueError("Processed statement verification failed.")
    digest = sha256(data).hexdigest()
    name = f'{item["digest"][:24]}-{digest[:16]}.xlsx'
    dest = _path(archive, item, name)
    if dest.exists() and dest.read_bytes() != data:
        dest = dest.with_name(f'{item["digest"][:24]}-{uuid4().hex[:16]}.xlsx')
        name = dest.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
        pending = Path(tmp.name)
        tmp.write(data)
    try:
        if dest.exists():
            if dest.read_bytes() != data:
                raise ValueError("Existing processed statement is inconsistent.")
        else:
            pending.rename(dest)
        db.execute("""INSERT OR REPLACE INTO processed_statements
                   (digest,provider,profile,kind,version,filename,workbook,checksum,n)
                   VALUES(?,?,?,?,?,?,?,?,?)""", (*_key(item), item["filename"], name, digest, len(rows)))
    finally:
        pending.unlink(missing_ok=True)
    return dest


def cached(archive, item):
    with archive.connect() as db:
        entry = db.execute("""SELECT * FROM processed_statements WHERE
              digest=? AND provider=? AND profile=? AND kind=? AND version=?""", _key(item)).fetchone()
    if entry is None:
        return None
    path = _path(archive, item, entry["workbook"])
    if not path.is_file():
        old = _path(archive, item, entry["workbook"], legacy=True)
        if not old.is_file():
            raise InvalidWorkbook("Processed workbook missing.")
        data = old.read_bytes()
        if sha256(data).hexdigest() != entry["checksum"] or len(_decode(data, entry)) != entry["n"]:
            raise InvalidWorkbook("Legacy extraction failed verification.")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as output:
            output.write(data)
    data = path.read_bytes()
    if sha256(data).hexdigest() != entry["checksum"]:
        raise InvalidWorkbook("Processed workbook missing or changed.")
    rows = _decode(data, entry)
    if len(rows) != entry["n"]:
        raise ValueError("Processed statement row count mismatch.")
    return rows, path


def _extract(provider, path, data, digest, label, plans, ask_pdf):
    batch = plans.setdefault(provider, {})
    try:
        tables = read_tables(provider, path.name, data, plans=batch, ask_pdf=ask_pdf)
    except LayoutRequired as exc:
        raise LayoutRequired(f"{label} needs a layout suggestion from local Qwen.") from exc
    if isinstance(tables, PaymentTables):
        batch[tables.signature] = tables.mapping
    export = recognize(provider, path.suffix.lower(), tables)
    if not export:
        raise ValueError(f"Use Statement Manager to check this layout or remove supplementary files. {label}")
    preview, errors = export.preview(dict(filename=path.name, sha256=digest,
        provider=provider, profile="Unassigned", sheet=export.sheet))
    if errors:
        raise ValueError(f"Check {len(errors)} invalid rows in {label}")
    rows = [o.model_dump(mode="json") for o in preview]
    return rows


def _tabular(archive, item, source, label):
    """Imported records already live in observations. Cache folder-only files separately."""
    digest, provider = item["digest"], item["provider"]
    if item["kind"] == "import":
        rows = archive.records(digest)
        if len(rows) != item["n"]:
            raise ValueError("Archived payment count mismatch.")
        return rows, "Reused SQLite import"

    key = (digest, provider, VERSION)
    with archive.connect() as db:
        entry = db.execute("""SELECT * FROM folder_tables
                            WHERE digest=? AND provider=? AND version=?""", key).fetchone()
    if entry and sha256(entry["payload"].encode()).hexdigest() == entry["checksum"]:
        rows = json.loads(entry["payload"])
        if len(rows) != entry["n"]:
            raise ValueError("Saved statement count mismatch.")
        if provider != "Paytm" or not rows or "provider_tag" in rows[0]:
            for r in rows:
                r.setdefault("provider_tag", None)
            return rows, "Reused"
    rows = _extract(provider, Path(item["filename"]), source, digest, label, {}, False)
    payload = json.dumps(rows, separators=(",", ":"))
    with archive.connect() as db:
        db.execute("""INSERT OR REPLACE INTO folder_tables
                   (digest,provider,version,filename,payload,checksum,n) VALUES(?,?,?,?,?,?,?)""",
                   (*key, item["filename"], payload, sha256(payload.encode()).hexdigest(), len(rows)))
    return rows, "Processed" if not entry else "Rebuilt changed SQLite data"


def collect(archive, selected, *, bank=None, ask_pdf=False, activity=None):
    """Select verified records by original hash, including imports predating the registry."""
    records, seen, plans = [], set(), {}
    movements = movement_index(bank) if bank else {}
    imported = {r["digest"]: r for r in archive.history() if r["state"] == "Imported"}
    for label, origin in selected.items():
        data = None
        if isinstance(origin, str):
            digest = origin
            if digest not in imported:
                raise ValueError("Refresh the selection to use an imported file.")
            item = dict(imported[digest], kind="import")
            data = archive.path(item).read_bytes()
            if sha256(data).hexdigest() != digest:
                raise ValueError("Archived source checksum mismatch.")
        else:
            provider, relative = origin
            if relative not in candidates(archive, provider):
                raise ValueError("Refresh the folder selection.")
            path = archive.root / PROVIDERS[provider] / relative
            if path.stat().st_size > 20*1024**2:
                raise ValueError("File exceeds 20 MB.")
            data = path.read_bytes()
            digest = sha256(data).hexdigest()
            if digest in imported and imported[digest]["provider"] == provider:
                item = dict(imported[digest], kind="import")
            else:
                item = dict(digest=digest, provider=provider, profile="Unassigned",
                            filename=path.name, kind="folder")
        if digest in seen:
            raise ValueError("Same file selected twice. Choose one copy per export.")
        seen.add(digest)
        if Path(item["filename"]).suffix.lower() in {".csv", ".xlsx", ".json"}:
            rows, action = _tabular(archive, item, data, label)
            dest = None
            if (movements and item["provider"] == "Paytm" and item["filename"].lower().endswith(".xlsx")
                    and (item["kind"] == "folder" or json.loads(item["config"] or "{}").get("adapter") == "provider-v1")):
                tables = read_tables("Paytm", item["filename"], data)
                source = dict(filename=item["filename"], sha256=digest, provider="Paytm", profile=item["profile"])
                extra = self_transfers(tables, source, movements)
                if extra:
                    rows.extend(extra)
                    action += f" + {len(extra)} self-transfer(s) resolved from SBI"
        else:
            action = "Processed"
            try:
                hit = cached(archive, item)
            except InvalidWorkbook:
                hit = None
                action = "Rebuilt missing or changed workbook"
            if hit is not None:
                rows, dest = hit
                action = "Reused"
            else:
                if item["kind"] == "import":
                    rows = archive.records(digest)
                    if len(rows) != item["n"]:
                        raise ValueError("Archived payment count mismatch.")
                    if action == "Processed":
                        action = "Reused SQLite import"
                else:
                    rows = _extract(provider, path, data, digest, label, plans, ask_pdf)
                with archive.connect() as db:
                    dest = publish(db, archive, item, rows)
        if activity is not None:
            activity.append({"Source": label, "Profile": item["profile"], "Status": action,
                             "Rows": len(rows), "Storage": "Excel" if dest else "SQLite",
                             "Workbook": str(dest) if dest else None})
        records.extend(rows)
    return records
