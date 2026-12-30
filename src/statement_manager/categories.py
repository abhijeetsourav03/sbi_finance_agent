"""Human decisions on explicit SBI movements. Similarity never assigns a category."""
from collections import defaultdict
from hashlib import sha256
import json
import re

from .enrichment import day, money, refs
from .normalize import paise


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
    suggest_categories(result)
    return sorted(set(latest.values()) - {None}, key=str.casefold)


def category_parts(label):
    """Return (main category, subcategory) without rewriting historical labels."""
    if not label:
        return None, None
    parts = [part.strip() for part in label.split("|")]
    if len(parts) == 2 and all(parts):
        return parts[1], parts[0]
    return label, None


def split_amounts(amounts, threshold, *, equal_in_upper=False):
    """Partition selected SBI IDs by a rupee threshold using exact paise."""
    limit = paise(threshold.strip(), "INR")
    if limit <= 0:
        raise ValueError("Enter a threshold above zero.")
    lower, upper = [], []
    for key, value in amounts.items():
        if value < limit or (value == limit and not equal_in_upper):
            lower.append(key)
        else:
            upper.append(key)
    return limit, lower, upper


def checked_label(category):
    if category is not None:
        category = category.strip()
        if not category or len(category) > 100 or not category.isprintable():
            raise ValueError("Enter a category of 1 to 100 printable characters.")
        if "|" in category and category_parts(category)[1] is None:
            raise ValueError("Use one category or enter Subcategory | Main category with both names filled in.")
    return category


def assign(archive, result, keys, category):
    _save(archive, result, dict.fromkeys(keys, checked_label(category)))


def assign_split(archive, result, lower, upper, low_label, high_label):
    if not lower or not upper or set(lower).intersection(upper):
        raise ValueError("Select two nonempty, separate sets of payments.")
    low, high = checked_label(low_label), checked_label(high_label)
    if not low or not high or low.casefold() == high.casefold():
        raise ValueError("Choose two different categories.")
    _save(archive, result, dict.fromkeys(lower, low) | dict.fromkeys(upper, high))


def _save(archive, result, decisions):
    if not decisions or not decisions.keys() <= result.bank.keys():
        raise ValueError("Select current SBI movements.")
    with archive.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        for k, category in decisions.items():
            token = movement(result.bank[k])
            previous = db.execute("""SELECT category FROM category_events WHERE movement=?
                ORDER BY event DESC LIMIT 1""", (token,)).fetchone()
            if (previous[0] if previous else None) != result.categories.get(k):
                raise ValueError("A category changed in another session. Refresh before saving.")
            db.execute("INSERT INTO category_events(movement,category) VALUES(?,?)", (token, category))


def paytm_details(result, observation_id):
    """Keep the actual Paytm descriptions separate from other apps' narration."""
    return list(dict.fromkeys(o["narration"].strip() for o in result.sources[observation_id]
                              if o.get("provider") == "Paytm" and (o.get("narration") or "").strip()))


def group_key(result, key):
    row = result.bank[key]
    side = "Debit" if money(row["debit"]) else "Credit"
    linked = {}
    if key in result.links:
        i = result.links[key][0]
        if set(result.differences(i)) & {"merchant", "counterparty", "vpa"}:
            return side, "Check sources", key
        details = {" ".join(value.casefold().split()) for value in paytm_details(result, i)}
        if len(details) > 1:
            return side, "Check sources", key
        if details:
            detail = next(iter(details))
            payee = re.sub(r"\b(?:upi|payment|paid|to|from|received|sent|transfer)\b", "", detail)
            if any(ch.isalpha() for ch in payee):
                return side, "Transaction Details", detail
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
    # Stripping references can leave identical bank boilerplate for unrelated movements.
    if refs(row["details"]) or row["reference"].strip():
        return side, "Individual", f"{day(row['date'])} / {key}"
    meaningful = re.sub(r"\b(?:upi|dr|cr|dep|wdl|tfr|transfer|payment)\b", "", text, flags=re.I)
    if not any(ch.isalpha() for ch in meaningful):
        return side, "Individual", key
    return side, "Bank-only group", text


def groups(result, include_labeled=False):
    buckets = defaultdict(list)
    for k in result.bank:
        if include_labeled or k not in result.categories:
            buckets[group_key(result, k)].append(k)
    return dict(sorted(buckets.items(), key=lambda item: (-len(item[1]), item[0])))


def suggest_categories(result):
    """Provisional only. Never propagate suggestions as approved evidence."""
    result.suggestions.clear()
    result.reasons.clear()
    for group, ids in groups(result, include_labeled=True).items():
        approved = {result.categories[k].casefold(): result.categories[k]
                    for k in ids if k in result.categories}
        for k in ids:
            if k in result.categories:
                continue
            if result.status(k) in ("Ambiguous", "Probable"):
                result.reasons[k] = "Check the UPI match"
                continue
            i = result.links[k][0] if k in result.links else None
            if i and result.differences(i):
                result.reasons[k] = "Check source differences"
                continue
            tag = (result.combined(i).get("provider_tag") or "").strip() if i else ""
            if tag and (not tag.isprintable() or len(tag) > 100 or "|" in tag
                        or tag.startswith(("=", "+", "-", "@"))):
                result.reasons[k] = "Check provider tag"
                continue
            if len(approved) > 1 or (approved and tag and tag.casefold() not in
                                    {category_parts(v)[0].casefold() for v in approved.values()}):
                result.reasons[k] = "Conflicting category evidence"
            elif approved:
                result.suggestions[k] = next(iter(approved.values()))
                result.reasons[k] = "Approved example in this group"
            elif tag:
                result.suggestions[k] = tag
                result.reasons[k] = "Provider tag"
            else:
                result.reasons[k] = "Needs your input"
