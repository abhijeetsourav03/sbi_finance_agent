"""One SBI movement per output row. Observations are evidence only."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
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


def refund_reference(row):
    """A REF credit may cite the original debit, not the app's refund ID."""
    match = re.search(r"\bUPI/REF/(\d{12})/CR\b", row["details"], re.I)
    return match[1] if match and money(row["credit"]) > 0 else None


def refund_candidate(obs):
    if obs["direction"] != "credit" or not identifiers(obs):
        return False
    text = obs.get("narration") or ""
    if not re.fullmatch(r"refund from\s+.+", text.strip(), re.I):
        return False
    # Apply all other status and instrument exclusions to the remaining text.
    return not hold(dict(obs, narration=text.strip()[6:]))


def add_refund_choices(bank, observations, sources, links, refunds, edges):
    """Only offer a human decision. Never assign a refund to a debit."""
    purchases = defaultdict(list)
    for k, (i, _, _) in links.items():
        if money(bank[k]["debit"]) <= 0:
            continue
        for obs in sources[i]:
            for ref in identifiers(obs):
                purchases[ref].append((bank[k], obs))
    for k, row in bank.items():
        ref = refund_reference(row)
        if not ref or k in links:
            continue
        amount, posted = money(row["credit"]), day(row["date"])
        for i in refunds[posted, amount]:
            refund = observations[i]
            if ref in identifiers(refund):
                edges[k][i] = "Possible refund. Same reference, date, amount and credit direction."
                continue
            party = " ".join(refund["narration"].casefold().split()).removeprefix("refund from ")
            for original, payment in purchases[ref]:
                if (day(original["date"]) > posted or amount > money(original["debit"])
                        or payment["provider"] != refund["provider"] or payment["profile"] != refund["profile"]
                        or " ".join((payment["narration"] or "").casefold().split()) != "paid to " + party):
                    continue
                suffixes = {account_suffix(o["payment_method"] or "") for o in (payment, refund)}
                if None not in suffixes and len(suffixes) > 1:
                    continue
                edges[k][i] = (f"Possible refund. SBI cites the {rupees(money(original['debit']))} debit "
                               f"on {day(original['date'])}. Merchant, refund date and amount agree. "
                               "The refund has a different UPI reference.")
                break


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

    sources: dict = field(default_factory=dict)
    categories: dict = field(default_factory=dict)
    suggestions: dict = field(default_factory=dict)
    reasons: dict = field(default_factory=dict)

    def combined(self, i):
        rows = self.sources[i]
        if len(rows) == 1:
            return rows[0]
        merged = dict(rows[0])
        for name in merged:
            values = list(dict.fromkeys(r.get(name) for r in rows if r.get(name) not in (None, "")))
            if len(values) == 1:
                merged[name] = values[0]
            elif len(values) > 1:
                merged[name] = " | ".join(map(str, values))
        return merged

    def differences(self, i):
        rows = self.sources[i]
        fields = ("merchant", "counterparty", "vpa", "mcc", "transaction_time", "payment_method", "provider_tag")
        return [f for f in fields if len({str(r[f]).strip().casefold() for r in rows if r.get(f)}) > 1]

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
    sources, representative = {}, {}
    refunds = defaultdict(list)
    clusters = defaultdict(list)
    by_day = defaultdict(lambda: defaultdict(list))
    for i, o in observations.items():
        suffix = account_suffix(o["payment_method"] or "")
        if account and suffix and suffix != account:
            continue
        if refund_candidate(o):
            refunds[o["transaction_date"], o["amount_paise"]].append(i)
            sources[i] = [o]
            continue
        if hold(o):
            continue
        key = (o["transaction_date"], o["amount_paise"], o["direction"])
        # Without a shared network reference even identical amounts remain independent.
        ref = next(iter(identifiers(o)), None)
        clusters[key, ref, None if ref else i].append(o)

    for (key, _ref, _unique), group in clusters.items():
        suffixes = {account_suffix(o["payment_method"] or "") for o in group} - {None}
        # Conflicting instruments must compete for a manual decision.
        bundles = [[o] for o in group] if len(suffixes) > 1 else [group]
        for bundle in bundles:
            i = bundle[0]["observation_id"]
            rows = {}
            for o in bundle:
                representative[o["observation_id"]] = i
                origin = (o.get("provider"), o.get("sha256") or o.get("filename"),
                          o.get("sheet"), o.get("row_number"))
                rows.setdefault(origin, o)
            sources[i] = list(rows.values())
            by_day[key[0]][key[1:]].append(i)

    exact, edges = defaultdict(list), defaultdict(dict)
    for k, row in bank.items():
        text = (row["details"] + " " + row["reference"]).lower()
        if refund_reference(row) or re.search(r"revers|refund|\brev\b|upi[ -]?lite|wallet", text):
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
                continue
            proof = "Same date, amount and direction"
            if numbers & other:
                proof += ", UPI reference"
                if len(numbers) == 1 and "upi" in text and not (refs(text) - numbers):
                    exact[k].append(i)
            for field in ("vpa", "counterparty", "merchant", "transaction_time"):
                if any(value and len(value) >= 4 and value.lower() in text
                       for value in (source[field] for source in sources[i])):
                    proof += ", " + field
            edges[k][i] = proof
    frequency = Counter(i for ids in exact.values() for i in ids)
    links = {k: (ids[0], "Exact", edges[k][ids[0]]) for k, ids in exact.items()
             if len(ids) == 1 and frequency[ids[0]] == 1}
    add_refund_choices(bank, observations, sources, links, refunds, edges)
    used = {v[0] for v in links.values()}
    for k, i in (approved or {}).items():
        i = representative.get(i, i)
        if k in links or i in used or i not in edges.get(k, {}):
            raise ValueError("Decision no longer valid. Recheck the selected sources.")
        links[k] = (i, "Confirmed", edges[k][i])
        used.add(i)
    choices = {k: {i: proof for i, proof in options.items() if i not in used}
               for k, options in edges.items() if k not in links}
    # Downstream review and categorization can only see evidence for an SBI row.
    relevant = used | {i for ids in choices.values() for i in ids}
    evidence = {i: o for i, o in observations.items() if i in relevant}
    return Result(bank, evidence, links, choices, {i: sources[i] for i in relevant})
