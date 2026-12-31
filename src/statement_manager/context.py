"""Read-only evidence for human review. Never produces matches or labels."""
from collections import defaultdict
from hashlib import sha256

from . import sbi_details
from .formats import read_tables
from .inbox import candidates
from .storage import PROVIDERS
from .enrichment import account_suffix, day, hold, identifiers, refs, rupees


def bank_values(row):
    return {name: rupees(value) if name in ("debit", "credit", "balance") and value is not None else value
            for name, value in row.items()}


def refund_clues(bank):
    """Review hints only. Keep every qualifying debit, including categorized rows."""
    debits = defaultdict(list)
    clues = defaultdict(dict)
    for key, row in bank.items():
        parts = sbi_details.parse(row["details"])
        ref = parts["sbi_number"]
        if parts["sbi_channel"] != "UPI" or not ref:
            continue
        identity = tuple((parts[field] or "").strip().casefold()
                         for field in ("sbi_party", "sbi_bank", "sbi_address"))
        signature = day(row["date"]), row["debit"] or row["credit"]
        if row["debit"]:
            debits[signature].append((key, ref, identity))
            continue
        for other, number, party in debits[signature]:
            if number == ref:
                clues[key][other] = "Same UPI reference"
            elif all(identity) and identity == party:
                clues[key][other] = "Same SBI party, bank and UPI address fragment. References differ."
    return dict(clues)


def refund_comparison(result, credit, candidates):
    rows = []
    for key in [credit, *candidates]:
        row = result.bank[key]
        parts = sbi_details.parse(row["details"])
        link = result.links.get(key)
        payment = result.combined(link[0]) if link else {}
        rows.append({"Movement": "Selected credit" if key == credit else "Possible original debit",
                     "Date": day(row["date"]), "Amount": rupees(row["credit"] or row["debit"]),
                     "SBI party": parts["sbi_party"], "Bank": parts["sbi_bank"],
                     "UPI address fragment": parts["sbi_address"], "SBI UPI reference": parts["sbi_number"],
                     "Linked UPI description": payment.get("narration"), "Your category": result.categories.get(key),
                     "SBI ID": key})
    return rows


def selected_records(records, account):
    for obs in records:
        suffix = account_suffix(obs["payment_method"] or "")
        if not (account and suffix and suffix != account):
            yield obs


def review_sources(result, keys, records, account=""):
    """Surface same-day, same-amount, same-direction records for inspection only."""
    used = {o["observation_id"] for i, _, _ in result.links.values() for o in result.sources[i]}
    index = defaultdict(list)
    for o in selected_records(records, account):
        if o["observation_id"] not in used:
            index[o["transaction_date"], o["amount_paise"], o["direction"]].append(o)
    context = {}
    for k in keys:
        if k in result.links:
            continue
        row = result.bank[k]
        debit = (row["debit"] or 0)
        signature = day(row["date"]), debit or row["credit"], "debit" if debit else "credit"
        if signature in index:
            available = [o for o in index[signature] if o.get("direction_from_sbi", k) == k]
            if available:
                context[k] = available
    return context


def context_for(result, key, records, account=""):
    row = result.bank[key]
    date = day(row["date"])
    amount = row["debit"] or row["credit"]
    direction = "debit" if (row["debit"] or 0) else "credit"
    numbers = refs(row["details"]) | refs(row["reference"])
    linked = {o["observation_id"]: k for k, (i, _, _) in result.links.items() for o in result.sources[i]}
    candidates = {o["observation_id"] for i in result.choices.get(key, {}) for o in result.sources[i]}

    def overlap(other_date, other_amount, other_refs):
        reasons = []
        if numbers & other_refs:
            reasons.append("Shared reference")
        if date == other_date and amount == other_amount:
            reasons.append("Same date and amount")
        return reasons

    bank_rows, payments = [], []
    for k, other in result.bank.items():
        if k == key:
            continue
        why = overlap(day(other["date"]), other["debit"] or other["credit"],
                      refs(other["details"]) | refs(other["reference"]))
        if why:
            bank_rows.append({"Shown because": ", ".join(why), **bank_values(other),
                              "Your category": result.categories.get(k)})
    for obs in selected_records(records, account):
        i = obs["observation_id"]
        other_refs = identifiers(obs)
        why = overlap(obs["transaction_date"], obs["amount_paise"], other_refs)
        if linked.get(i) == key:
            relation = result.status(key)
            why.insert(0, result.links[key][2])
        elif i in candidates:
            relation = "Unconfirmed candidate"
        elif why:
            relation = "Context only"
        else:
            continue
        differences = []
        if obs["transaction_date"] != date:
            differences.append("Different date")
        if obs["amount_paise"] != amount:
            differences.append("Different amount")
        if obs["direction"] != direction:
            differences.append("Different direction")
        if numbers and other_refs and not numbers & other_refs:
            differences.append("Different reference")
        if i in linked and linked[i] != key:
            differences.append("Linked to another SBI row")
        if reason := hold(obs):
            differences.append(reason)
        payments.append({"Relation": relation, "Transaction Details": obs["narration"],
                         "UPI reference": obs.get("upi_reference"), "UPI notes": obs.get("notes"),
                         "Amount": rupees(obs["amount_paise"]), "Direction": obs["direction"],
                         "Shown because": ", ".join(why), "Checks": ", ".join(differences),
                         **{k: v for k, v in obs.items() if k not in ("amount_paise", "direction", "narration", "upi_reference", "notes")}})
    return bank_rows, payments


def folder_cells(archive, payment):
    """Only inspect the same verified local source, without asking a model."""
    provider = payment["provider"]
    for relative in candidates(archive, provider):
        if relative.name != payment["filename"]:
            continue
        path = archive.root / PROVIDERS[provider] / relative
        if path.stat().st_size > 20 * 1024**2:
            continue
        data = path.read_bytes()
        if sha256(data).hexdigest() != payment["sha256"]:
            continue
        tables = read_tables(provider, relative.name, data, ask_pdf=False)
        rows = tables.get(payment["sheet"], [])
        number = payment["row_number"]
        if 1 <= number <= len(rows):
            return rows[number-1]
    raise ValueError("Source row unavailable.")
