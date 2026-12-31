"""Local, direction-aware suggestions from explicit transaction evidence."""
from pathlib import Path
from unicodedata import normalize
import json
import re

from . import sbi_details


def words(text):
    return re.findall(r"[^\W_]+", normalize("NFKC", text or "").casefold())


def _catalog():
    path = Path(__file__).with_name("transaction_categories.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    codes, phrases = {}, {"credit": {}, "debit": {}}
    for label, entries in data["merchant_codes"].items():
        for code in entries:
            if not re.fullmatch(r"[0-9]{4}", code) or code in codes:
                raise ValueError(f"Invalid or repeated merchant code {code}")
            codes[code] = label
    for direction, categories in data["phrases"].items():
        for label, entries in categories.items():
            for text in entries:
                tokens = tuple(words(text))
                for side in (phrases if direction == "both" else [direction]):
                    if len(tokens) < 2 or tokens in phrases[side]:
                        raise ValueError(f"Invalid or repeated transaction phrase {text}")
                    phrases[side][tokens] = label
    for side, categories in data["standalone"].items():
        for label, entries in categories.items():
            for token in entries:
                if words(token) != [token] or (token,) in phrases[side]:
                    raise ValueError(f"Invalid standalone description {token}")
                phrases[side][(token,)] = label
    for label in set(codes.values()).union(*(m.values() for m in phrases.values())):
        if not label or not label[0].isalpha() or not label.isprintable() or "|" in label or len(label) > 100:
            raise ValueError("Invalid transaction category")
    return codes, phrases


MCC, PHRASES = _catalog()
MAX_WORDS = max(len(phrase) for rules in PHRASES.values() for phrase in rules)
UNCERTAIN = {"not", "no", "never", "failed", "failure", "pending", "cancelled", "canceled",
             "declined", "rejected", "disputed", "awaiting", "unsuccessful", "requested", "expected"}


def phrase_matches(tokens, side):
    """Prefer the longest phrase at each position, e.g. ATM withdrawal fee."""
    if len(tokens) == 1 and tuple(tokens) in PHRASES[side]:
        yield PHRASES[side][tuple(tokens)], tokens[0]
        return
    position = 0
    while position < len(tokens):
        for size in range(min(MAX_WORDS, len(tokens) - position), 1, -1):
            phrase = tuple(tokens[position:position + size])
            if phrase in PHRASES[side]:
                yield PHRASES[side][phrase], " ".join(phrase)
                position += size
                break
        else:
            position += 1


def transaction_hint(row, payment, merchant):
    """Return a provisional label and reason, or a reason to require review."""
    side = "debit" if row["debit"] else "credit"
    other = "credit" if side == "debit" else "debit"
    matches = {}
    opposite = set()
    narration = row["details"]
    parsed = sbi_details.parse(narration)
    if parsed["sbi_channel"] == "UPI" and parsed["sbi_number"]:
        # A payee, bank code, VPA or branch name is not a purpose statement.
        narration = parsed["sbi_remarks"]
    description = payment.get("narration") or ""
    if re.match(r"(?i)^(paid to|sent to|received from)\s", description.strip()):
        description = ""
    for field, text in (("Bank narration", narration), ("UPI description", description),
                        ("UPI notes", payment.get("notes"))):
        tokens = words(text)
        if not tokens:
            continue
        found = list(phrase_matches(tokens, side))
        uncertain = UNCERTAIN.intersection(tokens)
        if found == [("Reversal", "failed transaction reversal")]:
            uncertain.discard("failed")
        if found and (uncertain or "?" in text):
            return None, "Uncertain transaction wording"
        for category, phrase in found:
            matches.setdefault(category, f"{field} contains '{phrase}'")
        opposite.update(label for label, _ in phrase_matches(tokens, other))
    if len(matches) > 1:
        return None, "Conflicting transaction descriptions"
    if opposite.difference(matches):
        return None, "Check transaction direction and wording"
    if matches:
        return next(iter(matches.items()))
    if side == "credit":
        return None, None
    code = (payment.get("mcc") or "").strip()
    business = MCC.get(code)
    if business and merchant and merchant != business:
        return None, "Merchant name and category code disagree"
    if business:
        return business, f"Merchant category code {code}"
    if merchant:
        return merchant, "Merchant dictionary"
    return None, None
