"""Recognize only verified layouts. Keep logical row numbers aligned to source_rows."""
from dataclasses import dataclass
import re

from .exports import timestamp
from .formats import FormatError, Table
from .normalize import normalize, paise, temporal
from .pdf_layout import PaymentTables

PAYTM = ["Date", "Time", "Transaction Details", "Other Transaction Details (UPI ID or A/c No)",
         "Your Account", "Amount", "UPI Ref No.", "Order ID", "Remarks", "Tags", "Comment"]
PHONEPE = ["Date", "Time", "Transaction Details", "Transaction ID", "UPI Reference Number",
           "Transaction Type", "Credit/debit instrument", "Amount"]
GOOGLE = ["Event", "Timestamp", "Product details"]
NAVI = ["Date", "Time", "Transaction Details", "Account", "Amount", "PDF page"]
FIELDS = ["date", "amount", "direction", "narration", "source_record_id",
          "upi_reference", "payment_method", "notes", "status", "upi_transaction_id", "counterparty", "provider_tag"]


@dataclass
class Export:
    sheet: str
    header: int
    projected: Table
    review: dict[int, str]
    metadata: int

    def config(self) -> dict:
        return {"adapter": "provider-v1", "sheet": self.sheet, "header": self.header,
                "review": {str(n): reason for n, reason in self.review.items()}, "metadata": self.metadata}

    def preview(self, source: dict):
        if self.review and not any(self.projected[self.header+1:]):
            return [], {}
        return normalize(self.projected, self.header, {k:i for i,k in enumerate(FIELDS)},
                         "INR", "DMY", source)


def paytm(row):
    text, money = row[2], row[5].strip()
    if len(row) != len(PAYTM):
        raise ValueError
    if not money.startswith(("+", "-")):
        if re.match(r"(?i)^(money (un)?blocked for|transferred to self)\b", text) and paise(money, "INR"):
            return "Unsigned hold, release or self-transfer. Direction unverified."
        raise ValueError
    return paytm_fields(row, money[1:], "credit" if money[0]=="+" else "debit")


def paytm_fields(row, amount, direction):
    day, clock, text, _, account, _, ref, order, remarks, tag, comment = row
    notes = "\n".join(v for v in (remarks, comment) if v)
    return [day+" "+clock, amount, direction, text, order, ref, account, notes,
            "", "", "", tag]


def self_transfers(tables, source, movements):
    """Resolve only unsigned self-transfers for this comparison. Never change intake."""
    layout = recognize("Paytm", ".xlsx", tables)
    if not layout:
        return []
    projected = [[] for _ in layout.projected]
    projected[layout.header] = FIELDS
    owners = {}
    for n in layout.review:
        row = tables[layout.sheet][n-1]
        if not re.match(r"(?i)^transferred to self\b", row[2]):
            continue
        try:
            date, _ = temporal(row[0].strip(), row[1].strip(), "DMY")
        except ValueError:
            continue  # Still held in the original statement.
        matches = movements.get((date.isoformat(), paise(row[5].strip(), "INR"), row[6].strip()), [])
        if len(matches) != 1:
            continue
        owner, direction = matches[0]
        owners[n] = owner
        projected[n-1] = paytm_fields(row, row[5], direction)
    if not owners:
        return []
    records, errors = normalize(projected, layout.header, {k:i for i,k in enumerate(FIELDS)},
                                "INR", "DMY", dict(source, sheet=layout.sheet))
    if errors:
        raise ValueError("Check unsigned Paytm rows " + ", ".join(map(str, errors)))
    return [dict(r.model_dump(mode="json"), direction_from_sbi=owners[r.row_number]) for r in records]


def phonepe(row):
    day, clock, text, txn, ref, kind, instrument, money = [v.strip() for v in row]
    return [day+" "+clock, money, kind, text, txn, ref, instrument]


def google(row):
    event, value, details = row
    match = re.match(r"^(Paid|Sent|Received)\s+(\u20b9[\d,.]+)(?:\s|$)", event)
    if not match:
        if re.search(r"(?i)\u20b9|\bINR\b|^(Paid|Sent|Received)\b", event):
            raise ValueError
        return "Activity without an explicit payment amount. Review separately."
    date = timestamp(value, ["%b %d, %Y, %I:%M:%S %p IST", "%d %b %Y, %H:%M:%S IST"])
    states = [s.strip() for s in details.splitlines()
              if s.strip().casefold() in {"completed","failed","pending","cancelled","refunded","reversed"}]
    if len(states) > 1:
        raise ValueError
    return [date+"+05:30", match[2], match[1], event, "", "", "", "", states[0] if states else ""]


def navi(row):
    day, clock, text, account, money, _ = row
    date = timestamp(day+" "+clock, ["%d %b %Y %I:%M %p"])
    match = re.match(r"^(Paid to|Received from)\b", text, re.I)
    ids = re.findall(r"(?im)^UPI txn ID:\s*(\d{12})\s*$", text)
    if not match or len(ids) != 1 or not money.startswith("\u20b9"):
        raise ValueError
    return [date, money, "debit" if match[1].lower()=="paid to" else "credit",
            text, "", "", account, "", "", ids[0]]


LAYOUTS = {
    ("Paytm",".xlsx"): (PAYTM, paytm),
    ("PhonePe",".csv"): (PHONEPE, phonepe),
    ("Google Pay",".html"): (GOOGLE, google),
    ("Navi",".pdf"): (NAVI, navi),
}
FOOTER = ("This is an automatically", "Visit https://www.phonepe.com",
          "Do not fall prey to fict", "The contents of this ema")


def supplementary(provider: str, table: Table) -> bool:
    if provider != "Google Pay" or not table:
        return False
    names = [h.strip().casefold() for h in table[0]]
    return names in (
        ["date", "currency", "reward amount", "rewards description"],
        ["time", "transaction id", "description", "product", "payment method", "status", "amount"],
        ["time", "transaction id", "description", "memo", "payment method", "status", "amount"],
    )


def recognize(provider: str, suffix: str, tables: dict[str, Table]) -> Export | None:
    if isinstance(tables, PaymentTables):
        sheet, rows = next(iter(tables.items()))
        projected = [FIELDS]
        for instant, amount, direction, text, ref, instrument, party, page in rows[1:]:
            projected.append([instant, amount, direction, text, "", ref, instrument, "", "", "", party])
        return Export(sheet, 0, projected, {}, 0)
    layout = LAYOUTS.get((provider, suffix))
    if not layout:
        return None
    headers, parse = layout
    matches = [(sheet, n) for sheet, table in tables.items() for n,row in enumerate(table[:30])
               if [v.strip() for v in row] == headers]
    if not matches:
        return None
    if len(matches) > 1:
        raise FormatError("Multiple payment tables found. Check each worksheet separately.")
    sheet, header = matches[0]
    rows = tables[sheet]
    end = len(rows)
    if parse is phonepe and end >= 4 and all(
        len(row)==1 and row[0].startswith(prefix) for row,prefix in zip(rows[-4:], FOOTER)
    ):
        end -= 4
    review = {}
    projected = [[] for _ in rows]
    projected[header] = FIELDS
    invalid = []
    metadata = header + len(rows) - end
    for index in range(header+1, end):
        row = rows[index]
        if not any(v.strip() for v in row):
            metadata += 1
            continue
        try:
            result = parse(row)
            if isinstance(result, str):
                review[index+1] = result
            else:
                projected[index] = result
        except (ValueError, IndexError):
            invalid.append(str(index+1))
    if invalid:
        raise FormatError(f"Unexpected {provider} layout on {len(invalid)} row(s). "
                          "Check rows " + ", ".join(invalid[:12]) + ". No records imported.")
    return Export(sheet, header, projected, review, metadata)
