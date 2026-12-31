"""Write a separate reconciliation report and read back the bank ledger."""
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell import Cell
from openpyxl.utils import get_column_letter

from . import sbi_details
from .categories import category_parts
from .enrichment import money
from .formats import excel_tables
from .normalize import Observation
from .party import broker_details

FIELDS = [k for k in Observation.model_fields if k != "canonical_transaction_id"]
FIELD_LABELS = {"amount_paise": "amount (INR)", "narration": "description"}
LABELS = ["UPI " + FIELD_LABELS.get(k, k) for k in FIELDS]
LEDGER_FIELDS = [k for k in FIELDS if k not in {"transaction_date", "amount_paise", "direction"}]
MONEY = {"debit", "credit", "balance", "UPI amount (INR)"}


def append(sheet, row, headers):
    cells = []
    for value, label in zip(row, headers, strict=False):
        cell = Cell(sheet, value=value)
        cells.append(cell)
        if isinstance(value, Decimal):
            # Supply the exact numeric XML token to bypass %.16g conversion.
            cell.value = format(value, "f")
            cell.data_type = "n"
        elif isinstance(cell.value, str):
            cell.data_type = "s"
        if label in MONEY:
            cell.number_format = '"\u20b9"#,##0.00;[Red]-"\u20b9"#,##0.00'
    sheet.append(cells)


def enriched_row(result, key):
    """Shared workbook and review columns. SBI amounts remain in paise."""
    bank = result.bank[key]
    parsed = sbi_details.parse(bank["details"])
    link = result.links.get(key)
    payment = result.combined(link[0]) if link else {}
    differences = result.differences(link[0]) if link else []
    category = result.categories.get(key)
    main, sub = category_parts(category)
    broker, entity, evidence = broker_details(result, key)
    fields = {
        "UPI description": payment.get("narration"),
        "Broker platform": broker,
        "Associated broker entity": entity,
        "Broker evidence": evidence,
        **{label: parsed[name] for name, (label, _) in sbi_details.COLUMNS.items()},
        "Match": result.status(key),
        "Evidence": link[2] if link else None,
        "Review required": bool((not link and result.choices.get(key)) or differences),
        "Suggested category": result.suggestions.get(key),
        "Category evidence": result.reasons.get(key),
        "Your category": category,
        "Main category": main,
        "Subcategory": sub,
        "UPI source count": len(result.sources[link[0]]) if link else 0,
        "Source differences": ", ".join(differences) or None,
        **{"UPI " + field: payment.get(field) for field in LEDGER_FIELDS if field != "narration"},
    }
    if bank.keys() & fields.keys():
        raise ValueError("SBI fields overlap enrichment columns.")
    return {**bank, **fields}


def workbook(result):
    book = Workbook()
    book.remove(book.active)
    columns = list(next(iter(result.bank.values())))
    sbi_labels = [label for label, _ in sbi_details.COLUMNS.values()]
    headers = list(enriched_row(result, next(iter(result.bank))))
    for name, labels in [
        ("Enriched Transactions", headers),
        ("Exact Matches", ["transaction_id", "Match", "Evidence"] + LABELS),
        ("Probable Matches", ["transaction_id", "Match", "Evidence"] + LABELS),
        ("Ambiguous Matches", ["transaction_id", "Match", "Evidence"] + LABELS),
        ("Unmatched SBI Transactions", columns + sbi_labels),
        ("Reconciliation Summary", ["Measure", "Value"]),
        ("Validation Report", ["Check", "Result"]),
        ("Confirmed Matches", ["transaction_id", "Match", "Evidence"] + LABELS),
    ]:
        sheet = book.create_sheet(name)
        sheet.append(labels)
        sheet.freeze_panes = "B2"
        for j, label in enumerate(labels, 1):
            sheet.column_dimensions[get_column_letter(j)].width = 44 if label == "UPI description" else max(20, len(label)+3)

    def source(o):
        return [Decimal(o[k])/100 if k == "amount_paise" else o[k] for k in FIELDS]

    linked = set()
    for k in result.bank:
        row = enriched_row(result, k)
        for name in ("debit", "credit", "balance"):
            if row[name] is not None:
                row[name] = Decimal(row[name])/100
        status = row["Match"]
        options = result.choices.get(k, {})
        if k in result.links:
            i, _, proof = result.links[k]
            linked.add(i)
            options = {i: proof}
        elif not options:
            labels = columns + sbi_labels
            append(book["Unmatched SBI Transactions"], [row[c] for c in labels], labels)
        append(book.worksheets[0], [row[c] for c in headers], headers)
        for i, evidence in options.items():
            for observation in result.sources[i]:
                append(book[status + " Matches"], [k, status, evidence] + source(observation), [""]*3 + LABELS)
    summary = book["Reconciliation Summary"]
    summary.append(["SBI transactions", len(result.bank)])
    summary.append(["Enriched SBI transactions", len(linked)])
    for status in ("Exact", "Confirmed", "Probable", "Ambiguous", "Unmatched"):
        summary.append([status, result.counts[status]])
    rows = list(result.bank.values())
    debit, credit = (sum((r[c] or 0) for r in rows) for c in ("debit", "credit"))
    opening = rows[0]["balance"] + (rows[0]["debit"] or 0) - (rows[0]["credit"] or 0)
    balance = opening
    gaps = 0
    for r in rows:
        gaps += balance + (r["credit"] or 0) - (r["debit"] or 0) != r["balance"]
        balance = r["balance"]
    for name, amount in (("Opening (derived)", opening), ("Debit", debit), ("Credit", credit), ("Closing", balance)):
        append(summary, [name, Decimal(amount)/100], ["", "balance"])
    validation = book["Validation Report"]
    corrections = getattr(result.bank, "corrected_cells", ())
    validation.append(["Excel precision artifacts resolved", len(corrections)])
    for number, field in corrections:
        validation.append([f"Master Transactions row {number}", field])
    validation.append(["Source balance discontinuities", gaps])
    validation.append(["SBI rows preserved", len(rows)])
    if len(linked) != len(result.links):
        raise ValueError("A UPI observation was reused.")
    validation.append(["Unique linked observations", sum(len(result.sources[i]) for i in linked)])
    for sheet in book:
        sheet.auto_filter.ref = sheet.dimensions
    output = BytesIO()
    book.save(output)
    data = output.getvalue()
    saved = excel_tables(data)["Enriched Transactions"]
    if saved[0] != headers:
        raise ValueError("Header verification failed.")
    for record, values in zip(rows, saved[1:], strict=True):
        for field, value in zip(columns, values):
            expected = record[field]
            if field in MONEY:
                if expected == (money(value) if value else None):
                    continue
            if expected != value:
                raise ValueError("SBI row verification failed.")
    return data
