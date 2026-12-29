"""Turn repeated payment blocks into a table using a constrained local layout proposal."""
from collections import Counter
from hashlib import sha256
import json
import re

from .exports import timestamp
from .formats import FormatError, PDF_LOCK, bounded
from .normalize import paise
from .schema import local_json

HEADER = "Date & time Transaction details Amount"
TABLE = "UPI payment blocks"
COLUMNS = ["Timestamp", "Amount INR", "Direction", "Activity", "UPI reference",
           "Instrument", "Counterparty", "PDF page"]
ROLES = ("date", "time", "activity", "reference", "instrument", "amount")
DATE = re.compile(r"\d{1,2} [a-zA-Z]{3,9}, \d{4}")
CLOCK = re.compile(r"\d{1,2}:\d{2} [AP]M")
ACTIVITY = re.compile(r"(Paid to|Received from) (.+)")
INSTRUMENT = re.compile(r"Paid (by|to) (.+)")
REFERENCE = re.compile(r"UPI reference number: ([0-9]{12})")


class LayoutRequired(FormatError):
    """User action is required before consulting local Ollama."""


class PaymentTables(dict):
    def __init__(self, rows, signature, mapping, learned):
        super().__init__({TABLE: bounded(rows)})
        self.signature = signature
        self.mapping = mapping
        self.learned = learned


def shape(value):
    # No strings from the document are forwarded to the model.
    if DATE.fullmatch(value):
        return "DD MMM, YYYY"
    if CLOCK.fullmatch(value):
        return "HH:MM AM/PM"
    if value.startswith(("\u20b9", "INR")):
        return "INR currency value"
    if REFERENCE.fullmatch(value):
        return "UPI reference number: digits"
    if INSTRUMENT.fullmatch(value) and re.search(r"\d{4}$", value):
        return "Paid by/to bank account ending in digits"
    if ACTIVITY.fullmatch(value):
        return "Paid to/Received from party name"
    return "unclassified text"


def propose_layout(tokens):
    prompt = ("Map the fields of one repeated payment block to zero-based positions. "
              "activity is the transfer involving a party, instrument is the bank account. "
              "Use each position exactly once. Return only a JSON object.\n" +
              json.dumps(dict(enumerate(tokens))))
    schema = {"type": "object", "properties": {
        role: {"type": "integer", "minimum": 0, "maximum": len(tokens)-1} for role in ROLES},
        "required": list(ROLES), "additionalProperties": False}
    return local_json(prompt, schema)


def extract_blocks(data):
    """Return None for unrelated layouts so ordinary PDF tables still work."""
    import pymupdf

    blocks = []
    totals = {}
    with PDF_LOCK, pymupdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass or not 1 <= len(doc) <= 100:
            raise FormatError("Use an unlocked PDF of at most 100 pages.")
        for page in doc:
            items = [(b[1], " ".join(b[4].split())) for b in page.get_text("blocks") if b[6] == 0]
            headers = [y for y, t in items if t == HEADER]
            if not headers and not page.number:
                return None
            n = page.number + 1
            if len(headers) != 1 or len(items) > 5000:
                raise FormatError(f"Check transaction header or page size on page {n}.")
            page_labels = [text for _, text in items if re.fullmatch(r"Page \d+ of \d+", text)]
            if page_labels and page_labels != [f"Page {n} of {len(doc)}"]:
                raise FormatError(f"Unexpected page numbering on page {n}.")
            values = []
            for i, (y, text) in enumerate(items):
                if text in ("Sent", "Received"):
                    if page.number or text in totals or i+1 == len(items):
                        raise FormatError("Check statement totals.")
                    totals[text] = paise(items[i+1][1], "INR")
                if y <= headers[0]:
                    if REFERENCE.fullmatch(text) or ACTIVITY.fullmatch(text):
                        raise FormatError(f"Payment outside the transaction area on page {n}.")
                    continue
                if re.fullmatch(r"Page \d+ of \d+", text) or text.startswith("Note:"):
                    continue
                values.append(text)
            if not values or len(values) % len(ROLES):
                raise FormatError(f"Incomplete or unfamiliar payment blocks on page {n}.")
            for start in range(0, len(values), len(ROLES)):
                blocks.append((n, values[start:start+len(ROLES)]))
    if set(totals) != {"Sent", "Received"}:
        raise FormatError("Both statement totals are needed to validate payment blocks.")
    return blocks, totals


def payment_tables(data, plans=None, ask=False, *, provider=None):
    parsed = extract_blocks(data)
    if parsed is None:
        return None
    blocks, totals = parsed
    tokens = [shape(v) for v in blocks[0][1]]
    signature = "payments-v1-" + sha256(json.dumps(tokens).encode()).hexdigest()
    mapping = (plans or {}).get(signature)
    # Verified Google Pay field order. Only masked shapes are embedded here.
    # Every row, direction and both printed totals still have to validate.
    if mapping is None and provider == "Google Pay" and tokens == [
        "DD MMM, YYYY", "HH:MM AM/PM", "Paid to/Received from party name",
        "UPI reference number: digits", "Paid by/to bank account ending in digits",
        "INR currency value",
    ]:
        mapping = dict(zip(ROLES, range(len(ROLES))))
    learned = mapping is None
    if learned:
        if not ask:
            raise LayoutRequired("This PDF needs a layout suggestion from local Qwen.")
        mapping = propose_layout(tokens)
    if (not isinstance(mapping, dict) or set(mapping) != set(ROLES)
            or any(type(i) is not int for i in mapping.values())
            or set(mapping.values()) != set(range(len(ROLES)))):
        raise FormatError("Invalid local layout proposal. No payments imported.")
    rows = [COLUMNS]
    sums = Counter()
    for n, block in blocks:
        date, clock, text, ref, account, amount = (block[mapping[k]] for k in ROLES)
        activity = ACTIVITY.fullmatch(text)
        instrument = INSTRUMENT.fullmatch(account)
        reference = REFERENCE.fullmatch(ref)
        if not (activity and instrument and reference and DATE.fullmatch(date) and CLOCK.fullmatch(clock)
                and amount.startswith(("\u20b9", "INR"))):
            raise FormatError(f"Payment layout failed validation on page {n}, record {len(rows)}.")
        debit = activity[1] == "Paid to"
        if debit != (instrument[1] == "by"):
            raise FormatError(f"Conflicting payment direction on page {n}, record {len(rows)}.")
        instant = timestamp(date+" "+clock, ["%d %b, %Y %I:%M %p", "%d %B, %Y %I:%M %p"])
        sums["Sent" if debit else "Received"] += paise(amount, "INR")
        rows.append([instant, amount, "debit" if debit else "credit", text, reference[1],
                     instrument[2], activity[2], str(n)])
    if any(sums[k] != v for k, v in totals.items()):
        raise FormatError("Extracted payments disagree with the printed sent or received total.")
    return PaymentTables(rows, signature, mapping, learned)


def payment_workbook(tables):
    """Export the validated projection without losing leading zeros or INR precision."""
    from decimal import Decimal
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter
    from .formats import excel_tables
    from .report import append

    book = Workbook()
    sheet = book.active
    sheet.title = TABLE
    sheet.freeze_panes = "B2"
    sheet.append(COLUMNS)
    for index, width in enumerate((24, 18, 14, 44, 23, 36, 38, 14), 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    for row in tables[TABLE][1:]:
        values = row.copy()
        values[1] = Decimal(paise(values[1], "INR")) / 100
        append(sheet, values, COLUMNS)
        sheet.cell(sheet.max_row, 2).number_format = '"\u20b9"#,##0.00'
    sheet.auto_filter.ref = sheet.dimensions
    buf = BytesIO()
    book.save(buf)
    data = buf.getvalue()
    saved = excel_tables(data)[TABLE]
    for actual, expected in zip(saved[1:], tables[TABLE][1:], strict=True):
        if (actual[0] != expected[0] or actual[2:] != expected[2:]
                or paise(actual[1], "INR") != paise(expected[1], "INR")):
            raise FormatError("Payment workbook verification failed.")
    return data
