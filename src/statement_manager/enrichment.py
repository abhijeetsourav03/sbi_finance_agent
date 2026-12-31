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
    """SBI debit, credit and balance are integer paise. Empty cells remain None."""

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
                row[field] = None
                continue
            is_numeric = ("Master Transactions", n, col) in numeric
            try:
                value = money(token, excel_number=is_numeric)
            except ValueError as exc:
                raise ValueError(f"Master Transactions row {n}, {field}. {exc}") from None
            exact = Decimal(value) / 100
            if is_numeric and Decimal(token) != exact:
                rows.corrected_cells.append((n, field))
            row[field] = value
        debit, credit = (row["debit"] or 0), (row["credit"] or 0)
        if (not key.strip() or key in rows or row["balance"] is None or min(debit, credit) < 0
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
    if obs["direction"] != "credit" and re.search(r"refund|revers", text, re.I):
        return "Check status"
    if re.search(r"wallet|upi[ -]?lite|credit card|failed|pending|cancelled", text, re.I):
        return "Separate instrument or status review"
    if re.search(r"\b(?:hdfc|icici|axis|kotak|canara|pnb|bob|idfc|yes bank|bank of baroda)\b",
                 obs["payment_method"] or "", re.I):
        return "Other bank instrument"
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
    match_reasons: dict = field(default_factory=dict)
    match_checks: dict = field(default_factory=dict)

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


BASE = "Same date, amount and direction"


def mutual_pairs(edges):
    """Both ends must agree on a single candidate, independent of input order."""
    counts = Counter(i for ids in edges.values() for i in ids)
    return [(k, ids[0]) for k, ids in edges.items() if len(ids) == 1 and counts[ids[0]] == 1]


def movement_refs(row, text):
    return refs(row["reference"]) | set(re.findall(
            r"\b(?:upi|utr|rrn)[\s:/-]+(?:(?:dr|cr|ref|p2p|p2m)[\s:/-]+)?(\d{12})(?!\d)", text))


def movement_index(bank):
    """Only a single SBI movement can supply an unsigned payment's direction."""
    index = defaultdict(list)
    for k, row in bank.items():
        text = (row["details"] + " " + row["reference"]).lower()
        debit = (row["debit"] or 0)
        for ref in movement_refs(row, text):
            signature = day(row["date"]), debit or row["credit"], ref
            index[signature].append((k, "debit" if debit else "credit"))
    return index


def break_ties(bank, rows, options, sources):
    evidence = {k: {i: BASE for i in options if options[i] in (None, k)} for k in rows}
    matches = defaultdict(list)
    numbers = {}
    ids = {i: identifiers(sources[i][0]) for i in options}
    for k, text in rows.items():
        numbers[k] = movement_refs(bank[k], text)
        for i in evidence[k]:
            if numbers[k] & ids[i]:
                matches[k].append(i)
                evidence[k][i] += ", UPI reference"
    pairs = mutual_pairs(matches)
    if pairs:
        return pairs, evidence

    # Weaker details cannot displace a shared reference or resolve conflicting IDs.
    referenced = {i for candidates in matches.values() for i in candidates}
    details = defaultdict(list)
    for k, text in rows.items():
        for i in evidence[k]:
            if i not in matches[k] and (matches[k] or i in referenced or (numbers[k] and ids[i])):
                continue
            for field in ("vpa", "counterparty", "merchant", "transaction_time"):
                if any(value and len(value) >= 4 and re.search(r"(?<!\w)" + re.escape(value.lower()) + r"(?!\w)", text)
                       for value in (source.get(field) for source in sources[i])):
                    evidence[k][i] += ", " + field
                    if i not in details[k]:
                        details[k].append(i)
    return mutual_pairs(details), evidence


def reconcile(bank, records, approved=None, account=""):
    if any(type(o["amount_paise"]) is not int or o["amount_paise"] <= 0 for o in records):
        raise ValueError("UPI amounts must be positive integer paise.")
    observations = {o["observation_id"]: o for o in records}
    if len(observations) != len(records):
        raise ValueError("Select each source observation once.")
    sources, representative = {}, {}
    clusters = defaultdict(list)
    by_day = defaultdict(lambda: defaultdict(list))
    excluded = defaultdict(Counter)
    dates, amounts = Counter(), Counter()
    for i, o in observations.items():
        key = (o["transaction_date"], o["amount_paise"], o["direction"])
        suffix = account_suffix(o["payment_method"] or "")
        reason = "Different account" if account and suffix and suffix != account else hold(o)
        if reason:
            excluded[key][reason] += 1
            continue
        # Without a shared network reference even identical amounts remain independent.
        ids = identifiers(o)
        ref = next(iter(ids)) if len(ids) == 1 else None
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
            dates[key[0]] += 1
            amounts[key[:2]] += 1

    reasons, checks = {}, defaultdict(list)
    buckets = defaultdict(dict)
    for k, row in bank.items():
        text = (row["details"] + " " + row["reference"]).lower()
        if re.search(r"upi[ -]?lite|wallet", text):
            reasons[k] = "SBI shows a wallet or UPI Lite movement"
            continue
        if "upi" not in text and not refs(row["reference"]) and not re.search(r"\b(?:utr|rrn)[\s:/-]+\d{12}\b", text):
            reasons[k] = "No UPI marker or recognized payment reference in SBI"
            continue
        debit = (row["debit"] or 0)
        key = day(row["date"]), debit or row["credit"], "debit" if debit else "credit"
        buckets[key][k] = text

    links, choices = {}, {}
    decisions = dict(approved or {})
    for (date, amount, direction), rows in buckets.items():
        # A bank-derived direction is valid only for its original SBI row.
        options = {i: next((o["direction_from_sbi"] for o in sources[i] if o.get("direction_from_sbi")), None)
                   for i in by_day[date][amount, direction]}
        competition = (f"{len(rows)} SBI row{'s' if len(rows) != 1 else ''} / "
                       f"{len(options)} payment{'s' if len(options) != 1 else ''}")
        rejected = excluded.get((date, amount, direction))
        for k in rows:
            for criterion, value, count in (("Date", date, dates[date]),
                                            ("Amount", rupees(amount), amounts[date, amount]),
                                            ("Direction", direction.title(), len(options))):
                checks[k].append((criterion, value, f"{count} eligible payment{'s' if count != 1 else ''}"))
                if not count:
                    break
            if rejected:
                checks[k].append(("Excluded", "Same date, amount and direction",
                                  ", ".join(f"{why} ({n})" for why, n in rejected.items())))
            if not records:
                reasons[k] = "No UPI records in this comparison"
            elif not options and rejected:
                reasons[k] = "Excluded payment(s) - " + ", ".join(rejected)
            elif not dates[date]:
                reasons[k] = "No eligible UPI payment on this date"
            elif not amounts[date, amount]:
                reasons[k] = "Same date, no matching amount"
            elif not options:
                reasons[k] = "Same date and amount, opposite direction"
            else:
                checks[k].append(("Competition", "Before confirmations", competition))
        for k in list(rows):
            if k in decisions:
                i = representative.get(decisions[k], decisions[k])
                if i not in options or options[i] not in (None, k):
                    raise ValueError("Decision no longer valid. Recheck the selected sources.")
                checks[k].append(("Decision", "User confirmation", "Saved selection"))
                links[k] = (i, "Confirmed", BASE + ", manually confirmed")
                del options[i], rows[k], decisions[k]
        while rows:
            options = {i: owner for i, owner in options.items() if owner is None or owner in rows}
            if not options:
                for k in rows:
                    reasons.setdefault(k, "Payment already linked or reserved for another SBI row")
                break
            if len(rows) == len(options) == 1:
                checks[next(iter(rows))].append(("Decision", "Only one pair left", "No further tie-break needed"))
                links[next(iter(rows))] = (next(iter(options)), "Exact", BASE + ", unique remaining pair")
                break
            pairs, evidence = break_ties(bank, rows, options, sources)
            winners = dict(pairs)
            for k in rows:
                winner = winners.get(k)
                if winner is not None:
                    detail = evidence[k][winner].removeprefix(BASE + ", ")
                    checks[k].append(("Tie resolved", "Matching fields", detail))
                elif pairs:
                    checks[k].append(("Tie", "Another SBI row won", "Recheck remaining payments"))
                else:
                    checks[k].append(("Tie unresolved", "Reference and payment details",
                                      "No unique pairing"))
            if not pairs:
                for k, ids in evidence.items():
                    reasons[k] = ("Tie unresolved after reference and payment details" if ids
                                  else "Payment reserved for another SBI row")
                choices.update(evidence)
                break
            for k, i in pairs:
                links[k] = (i, "Exact", evidence[k][i])
                del rows[k], options[i]
    if decisions:
        raise ValueError("Decision no longer valid. Recheck the selected sources.")
    for k, (i, status, proof) in links.items():
        reasons[k] = proof
        if any(o.get("direction_from_sbi") for o in sources[i]):
            checks[k].append(("Unsigned self-transfer", "Direction supplied by SBI",
                              "Unique date, amount and reference"))
            reasons[k] += ". SBI supplied direction by reference"
            links[k] = (i, status, proof + ", unsigned self-transfer direction from SBI by shared reference")
    used = {v[0] for v in links.values()}
    # Downstream review and categorization can only see evidence for an SBI row.
    relevant = used | {i for ids in choices.values() for i in ids}
    evidence = {i: o for i, o in observations.items() if i in relevant}
    return Result(bank, evidence, links, choices, {i: sources[i] for i in relevant},
                  match_reasons=reasons, match_checks=dict(checks))
