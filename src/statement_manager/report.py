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


def workbook(result):
    book = Workbook()
    book.remove(book.active)
    columns = list(next(iter(result.bank.values())))
    extra_fields = [field for field in LEDGER_FIELDS if field != "narration"]
    sbi_labels = [label for label, _ in sbi_details.COLUMNS.values()]
    headers = columns + ["UPI description", *sbi_labels, "Match", "Evidence", "Review required",
                         "Suggested category", "Category evidence", "Your category", "Main category",
                         "Subcategory", "UPI source count", "Source differences"] + ["UPI " + k for k in extra_fields]
    if len(set(headers)) != len(headers):
        raise ValueError("SBI fields overlap enrichment columns.")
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
    for k, row in result.bank.items():
        original = [Decimal(v) if c in MONEY and v else v or None for c, v in row.items()]
        parsed = sbi_details.parse(row["details"])
        parts = [parsed[key] for key in sbi_details.COLUMNS]
        status = result.status(k)
        options = result.choices.get(k, {})
        proof, extra, differences, count = None, [], [], 0
        description = None
        if k in result.links:
            i, _, proof = result.links[k]
            linked.add(i)
            combined = result.combined(i)
            count = len(result.sources[i])
            differences = result.differences(i)
            description = combined.get("narration")
            extra = [combined[field] for field in extra_fields]
            options = {i: proof}
        elif not options:
            append(book["Unmatched SBI Transactions"], original + parts, columns + sbi_labels)
        append(book.worksheets[0], original + [
            description, *parts, status, proof, bool((options and not extra) or differences),
            result.suggestions.get(k), result.reasons.get(k), result.categories.get(k),
            *category_parts(result.categories.get(k)), count, ", ".join(differences) or None] + extra, headers)
        for i, evidence in options.items():
            for observation in result.sources[i]:
                append(book[status + " Matches"], [k, status, evidence] + source(observation), [""]*3 + LABELS)
    summary = book["Reconciliation Summary"]
    summary.append(["SBI transactions", len(result.bank)])
    summary.append(["Enriched SBI transactions", len(linked)])
    for status in ("Exact", "Confirmed", "Probable", "Ambiguous", "Unmatched"):
        summary.append([status, result.counts[status]])
    rows = list(result.bank.values())
    debit, credit = (sum(money(r[c]) for r in rows) for c in ("debit", "credit"))
    opening = money(rows[0]["balance"]) + money(rows[0]["debit"]) - money(rows[0]["credit"])
    balance = opening
    gaps = 0
    for r in rows:
        gaps += balance + money(r["credit"]) - money(r["debit"]) != money(r["balance"])
        balance = money(r["balance"])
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
            if field in MONEY and expected and value:
                if money(expected) == money(value):
                    continue
            if expected != value:
                raise ValueError("SBI row verification failed.")
    return data
