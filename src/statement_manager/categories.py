"""Human decisions on explicit SBI movements. Similarity never assigns a category."""
from collections import defaultdict
from hashlib import sha256
import json
import re

from .enrichment import day, money


def movement(row):
    # Independent of the selected UPI files and of appended SBI history.
    identity = [row["transaction_id"], day(row["date"]), row["details"], row["reference"],
                money(row["debit"]), money(row["credit"]), money(row["balance"])]
    return sha256(json.dumps(identity).encode()).hexdigest()


def load_categories(archive, result):
    with archive.connect() as db:
        latest = dict(db.execute("""SELECT movement, category FROM category_events
            WHERE event IN (SELECT MAX(event) FROM category_events GROUP BY movement)""").fetchall())
    result.categories = {k: label for k, row in result.bank.items()
                         if (label := latest.get(movement(row)))}
    return sorted(set(latest.values()) - {None}, key=str.casefold)


def assign(archive, result, keys, category):
    if not keys or not set(keys) <= result.bank.keys():
        raise ValueError("Select current SBI movements.")
    if category is not None:
        category = category.strip()
        if not category or len(category) > 100 or not category.isprintable():
            raise ValueError("Enter a category of 1 to 100 printable characters.")
    with archive.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        for k in dict.fromkeys(keys):
            token = movement(result.bank[k])
            previous = db.execute("""SELECT category FROM category_events WHERE movement=?
                ORDER BY event DESC LIMIT 1""", (token,)).fetchone()
            if (previous[0] if previous else None) != result.categories.get(k):
                raise ValueError("A category changed in another session. Refresh before saving.")
            db.execute("INSERT INTO category_events(movement,category) VALUES(?,?)", (token, category))


def group_key(result, key):
    row = result.bank[key]
    side = "Debit" if money(row["debit"]) else "Credit"
    linked = {}
    if key in result.links:
        i = result.links[key][0]
        if set(result.differences(i)) & {"merchant", "counterparty", "vpa"}:
            return side, "Check sources", key
        linked = result.combined(i)
        for field in ("vpa", "merchant", "counterparty"):
            value = " ".join((linked.get(field) or "").casefold().split())
            if value:
                return side, field, value
    text = row["details"].casefold()
    # Collapse varying numeric bank references, retaining the actual payee text.
    text = " ".join(re.sub(r"\b\d{8,}\b", " ", text).split())
    recipient = re.search(r"\bupi/(?:dr|cr)/\s*/([^/]+)", text)
    if recipient and recipient[1].strip():
        return side, "SBI name", recipient[1].strip()
    narration = " ".join(re.sub(r"\b\d{8,}\b", " ", (linked.get("narration") or "").casefold()).split())
    if any(ch.isalpha() for ch in re.sub(r"\b(?:upi|payment|paid|to|from|received|sent|transfer)\b", "", narration)):
        return side, "Payment description", narration
    meaningful = re.sub(r"\b(?:upi|dr|cr|dep|wdl|tfr|transfer|payment)\b", "", text, flags=re.I)
    if not any(ch.isalpha() for ch in meaningful):
        return side, "Individual", key
    return side, "SBI description", text


def groups(result, include_labeled=False):
    buckets = defaultdict(list)
    for k in result.bank:
        if include_labeled or k not in result.categories:
            buckets[group_key(result, k)].append(k)
    return dict(sorted(buckets.items(), key=lambda item: (-len(item[1]), item[0])))
