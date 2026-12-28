"""One SBI movement per output row. Observations are evidence only."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
import re

from openpyxl.compat.strings import safe_string

from .formats import excel_tables
from .normalize import paise


def rupees(value: int) -> str:
    whole, fraction = divmod(abs(value), 100)
    digits = str(whole)
    groups = [digits[-3:]]
    digits = digits[:-3]
    while digits:
        groups.insert(0, digits[-2:])
        digits = digits[:-2]
    sign = "-" if value < 0 else ""
    return f"{sign}\u20b9{','.join(groups)}.{fraction:02}"


def display(row):
    return {("Amount (INR)" if k == "amount_paise" else k):
            rupees(v) if k == "amount_paise" else v for k, v in row.items()}


def money(value, *, excel_number=False):
    if value == "":
        return 0
    token = value.strip()
    try:
        if re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?", token):
            amount = Decimal(token)
        else:
            sign = -1 if token.startswith("-") else 1
            amount = Decimal(sign * paise(token.removeprefix("-"), "INR")) / 100
        if amount.copy_abs() >= 10**13:
            raise ValueError("Amount exceeds the supported INR range.")
        exact = amount.quantize(Decimal(".01"))
        # The legacy SBI writer uses openpyxl's 16-digit numeric serializer.
        # Compare its token exactly, without a tolerance or blanket rounding.
        if amount != exact and not (excel_number and safe_string(exact) == token):
            raise ValueError("Fractional paise. Check the original statement.")
        return int(exact * 100)
    except InvalidOperation:
        raise ValueError("Invalid INR number.") from None


class Ledger(dict):
    def __init__(self):
        super().__init__()
        self.corrected_cells = []


def day(value):
    for pattern in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(value, pattern).date().isoformat()
        except ValueError:
            continue
    raise ValueError("Unsupported SBI date.")


def master(data):
    numeric = set()
    table = excel_tables(data, numeric_cells=numeric).get("Master Transactions")
    required = {"transaction_id", "date", "details", "reference", "debit", "credit", "balance"}
    if not table or len(table) < 2 or not required.issubset(table[0]) or len(set(table[0])) != len(table[0]):
        raise ValueError("Expected a populated Master Transactions sheet with unique SBI columns.")
    rows = Ledger()
    positions = {k: table[0].index(k)+1 for k in ("debit", "credit", "balance")}
    for n, values in enumerate(table[1:], 2):
        if len(values) > len(table[0]):
            raise ValueError(f"Extra cells on SBI row {n}.")
        row = dict(zip(table[0], values + [""] * (len(table[0])-len(values))))
        key = row["transaction_id"]
        for field, col in positions.items():
            token = row[field]
            if not token:
                continue
            is_numeric = ("Master Transactions", n, col) in numeric
            try:
                value = money(token, excel_number=is_numeric)
            except ValueError as exc:
                raise ValueError(f"Master Transactions row {n}, {field}. {exc}") from None
            exact = Decimal(value) / 100
            if is_numeric and Decimal(token) != exact:
                rows.corrected_cells.append((n, field))
            row[field] = format(exact, ".2f")
        debit, credit = money(row["debit"]), money(row["credit"])
        if (not key.strip() or key in rows or not row["balance"] or min(debit, credit) < 0
                or (debit > 0) == (credit > 0)):
            raise ValueError(f"Check SBI row {n} for missing balance, invalid movement or duplicate ID.")
        day(row["date"])
        rows[key] = row
    return rows


def refs(text):
    return set(re.findall(r"(?<!\d)\d{12}(?!\d)", text))


def identifiers(obs):
    return {v for k in ("upi_reference", "bank_reference", "upi_transaction_id")
            if (v := obs[k]) and re.fullmatch(r"[0-9]{12}", v)}


def account_suffix(value):
    found = re.search(r"(?i)(?:x{2,}|\*{2,}|ending(?: in)?|a/c|account)\s*[-:]?\s*(\d{4})\b", value)
    return found[1] if found else None


def hold(obs):
    if (obs["status"] or "").strip().lower() not in ("", "success", "successful", "completed", "paid"):
        return "Check status"
    text = (obs["payment_method"] or "") + " " + (obs["narration"] or "")
    if re.search(r"wallet|upi[ -]?lite|credit card|refund|revers|failed|pending|cancelled", text, re.I):
        return "Separate instrument or status review"
    if re.search(r"\b(?:hdfc|icici|axis|kotak|canara|pnb|bob|idfc|yes bank|bank of baroda)\b",
                 obs["payment_method"] or "", re.I):
        return "Other bank instrument"
    if len(identifiers(obs)) > 1:
        return "Conflicting identifiers"
    return ""


@dataclass
class Result:
    bank: dict
    observations: dict
    links: dict
    choices: dict
    issues: dict

    def status(self, key):
        if key in self.links:
            return self.links[key][1]
        options = self.choices.get(key, {})
        if not options:
            return "Unmatched"
        return "Probable" if len(options) == 1 and self.degree[next(iter(options))] == 1 else "Ambiguous"

    def __post_init__(self):
        self.degree = Counter(i for options in self.choices.values() for i in options)
        self.counts = Counter(self.status(k) for k in self.bank)


def reconcile(bank, records, approved=None, account=""):
    observations = {o["observation_id"]: o for o in records}
    if len(observations) != len(records):
        raise ValueError("Select each source observation once.")
    issues, seen = {}, {}
    by_day = defaultdict(lambda: defaultdict(list))
    for i, o in observations.items():
        reason = hold(o)
        suffix = account_suffix(o["payment_method"] or "")
        if account and suffix and suffix != account:
            reason = "Different account suffix"
        if reason:
            issues[i] = reason
            continue
        key = (o["transaction_date"], o["amount_paise"], o["direction"])
        sig = (*key, tuple(sorted(identifiers(o))))
        if sig[-1] and sig in seen:
            issues[i] = "Duplicate of " + seen[sig]
            continue
        if sig[-1]:
            seen[sig] = i
        by_day[key[0]][key[1:]].append(i)

    exact, edges = defaultdict(list), defaultdict(dict)
    for k, row in bank.items():
        text = (row["details"] + " " + row["reference"]).lower()
        if re.search(r"revers|refund|\brev\b|upi[ -]?lite|wallet", text):
            continue
        debit = money(row["debit"])
        bucket = by_day[day(row["date"])]
        candidates = bucket[(debit or money(row["credit"]), "debit" if debit else "credit")]
        numbers = refs(row["reference"]) | set(re.findall(
            r"\b(?:upi|utr|rrn)[\s:/-]+(?:(?:dr|cr|ref|p2p|p2m)[\s:/-]+)?(\d{12})(?!\d)", text))
        if "upi" not in text and not numbers:
            continue
        for i in candidates:
            o = observations[i]
            other = identifiers(o)
            if "upi" not in text and not numbers.intersection(other):
                continue
            if numbers and other and numbers.isdisjoint(other):
                issues[i] = "Conflicting SBI reference"
                continue
            proof = "Same date, amount and direction"
            if numbers & other:
                proof += ", UPI reference"
                if len(numbers) == 1 and "upi" in text and not (refs(text) - numbers):
                    exact[k].append(i)
            for field in ("vpa", "counterparty", "merchant", "transaction_time"):
                value = o[field]
                if value and len(value) >= 4 and value.lower() in text:
                    proof += ", " + field
            edges[k][i] = proof
    frequency = Counter(i for ids in exact.values() for i in ids)
    links = {k: (ids[0], "Exact", edges[k][ids[0]]) for k, ids in exact.items()
             if len(ids) == 1 and frequency[ids[0]] == 1}
    used = {v[0] for v in links.values()}
    for k, i in (approved or {}).items():
        if k in links or i in used or i not in edges.get(k, {}):
            raise ValueError("Decision no longer valid. Recheck the selected sources.")
        links[k] = (i, "Confirmed", edges[k][i])
        used.add(i)
    choices = {k: {i: proof for i, proof in options.items() if i not in used}
               for k, options in edges.items() if k not in links}
    for i in used | {i for ids in choices.values() for i in ids}:
        issues.pop(i, None)
    return Result(bank, observations, links, choices, issues)
