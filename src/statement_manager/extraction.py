"""Deterministic execution of validated table plans."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from .discovery import DocumentPlan, kind, summary
from .normalize import normalize, paise
from .schema import names_for


@dataclass
class Extraction:
    records: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    mismatches: list = field(default_factory=list)
    checks: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    totals: Counter = field(default_factory=Counter)
    complete: bool = False

    def stats(self):
        return dict(count=len(self.records), debit=self.totals["debit"], credit=self.totals["credit"],
                    checks=self.checks, mismatches=self.mismatches, review=len(self.errors), skipped=len(self.skipped),
                    validation="failed" if self.errors else "verified" if self.complete else "limited")


def signed(text, unit):
    sign = -1 if text.startswith("-") else 1
    return sign * paise(text[1:].strip() if text.startswith(("+","-")) else text, unit)


def transaction(rule, header, raw, number, source):
    if len(raw) > len(header) and any(raw[len(header):]):
        raise ValueError("Extra data outside the mapped columns.")
    raw = raw + [""]*(len(header)-len(raw))
    values = {k: v.strip() for k,v in zip(rule.columns, raw) if k != "extra"}
    for role, heading in zip(rule.columns,header):
        if role in ("amount","balance","credit","debit"):
            unit = heading.casefold()
            if (("paise" in unit and rule.unit!="paise") or
                    (("inr" in unit or "\u20b9" in unit) and rule.unit!="INR")):
                raise ValueError("Currency unit conflicts with the source heading.")
    for k, delim in rule.after.items():
        if values[k]:
            if delim not in values[k]:
                raise ValueError("Missing literal delimiter.")
            values[k] = values[k].split(delim,1)[1].strip()
    balance = signed(values.pop("balance"), rule.unit) if "balance" in values else None
    if "status" in values:
        values["status"] = rule.statuses.get(values["status"], values["status"])
    if rule.direction == "explicit":
        values["direction"] = rule.directions.get(values["direction"], values["direction"])
    elif rule.direction.startswith("positive"):
        amount = signed(values["amount"], rule.unit)
        values["amount"] = str(abs(amount))
        values["direction"] = "credit" if (amount > 0) == (rule.direction == "positive_credit") else "debit"
    if rule.direction == "split":
        for k in ("credit","debit"):
            if values[k] and paise(values[k], rule.unit) == 0:
                values[k] = ""
    order = rule.date_format
    if order.startswith("D "):
        pattern = "%d %b %Y" if order == "D Mon YYYY" else "%d %B %Y"
        try:
            values["date"] = datetime.strptime(values["date"], pattern).date().isoformat()
        except ValueError:
            raise ValueError("Invalid named-month date.") from None
        order = "ISO"
    if order == "ISO" and kind(values["date"]) != "ISO date":
        raise ValueError("Expected ISO date.")
    unit = "paise" if rule.direction.startswith("positive") else rule.unit
    rows, errors = normalize([list(values),list(values.values())], 0,
                             {k:i for i,k in enumerate(values)}, unit, order, source)
    if errors:
        raise ValueError(next(iter(errors.values())))
    key = f"{source['sha256']}:{source['sheet']}:{number}"
    return rows[0].model_copy(update=dict(row_number=number, observation_id=sha256(key.encode()).hexdigest())), balance


def extract(item, tables, config):
    plan = DocumentPlan.model_validate(config)
    if plan.source_format != Path(item["filename"]).suffix.lower()[1:]:
        raise ValueError("Source format changed.")
    result = Extraction()
    groups = defaultdict(dict)
    for rule in plan.tables:
        if rule.sheet >= len(tables) or rule.header in groups[rule.sheet]:
            raise ValueError("Unknown sheet or repeated table boundary.")
        groups[rule.sheet][rule.header] = rule
    if plan.document_type == "unknown":
        result.errors.append("Select a known document type before approving.")
    if plan.ambiguities:
        result.errors.append("Clarify unresolved layout questions before approval.")
    source = {k:item[k] for k in ("provider","profile","filename")}
    source["sha256"] = item["digest"]
    ids, originals = set(), set()
    verified = []
    for index,(sheet,rows) in enumerate(tables.items()):
        source["sheet"] = sheet
        rules = groups[index]
        if any(n >= len(rows) for n in rules):
            raise ValueError("Header row outside sheet.")
        checks, sums, previous, rule, header = {}, Counter(), None, None, None
        count = 0
        for n,raw in enumerate(rows):
            where = f"Sheet {index+1}, row {n+1}"
            try:
                if n in rules:
                    if rule and count == start:
                        raise ValueError("Empty table.")
                    rule, header, start = rules[n], raw, count
                    if (len(rule.columns) != len(raw) or not any(raw)
                            or any("date" in kind(v) for v in raw) or summary(raw)):
                        raise ValueError("Header width mismatch.")
                    result.skipped.append((sheet,n+1,"header"))
                    continue
                if not any(v.strip() for v in raw):
                    result.skipped.append((sheet,n+1,"blank"))
                    continue
                if header and names_for(raw) == names_for(header):
                    result.skipped.append((sheet,n+1,"repeated header"))
                    continue
                key = summary(raw)
                if key:
                    nums = [v.strip() for v in raw[1:] if v.strip()]
                    if key in checks or len(nums)!=1 or key=="total":
                        raise ValueError("Unclear or repeated summary.")
                    unit = rule.unit if rule else rules[min(rules)].unit if rules else "INR"
                    if key=="transaction count":
                        if not nums[0].isdigit():
                            raise ValueError("Invalid transaction count.")
                        checks[key] = int(nums[0])
                    else:
                        checks[key] = signed(nums[0], unit)
                    if key=="opening balance":
                        if count:
                            raise ValueError("Opening balance appears after payments.")
                        previous = checks[key]
                    result.skipped.append((sheet,n+1,"summary"))
                    continue
                if not rule:
                    if sum(bool(v.strip()) for v in raw)>1 or any("date" in kind(v) for v in raw):
                        raise ValueError("Unmapped section or payment before header.")
                    result.skipped.append((sheet,n+1,"preamble"))
                    continue
                record,balance = transaction(rule, header, raw, n+1, source)
                identity = tuple(v.strip() for v in raw)
                if identity in originals:
                    raise ValueError("Repeated source row requires review.")
                originals.add(identity)
                for field_name in ("upi_reference","upi_transaction_id","source_record_id"):
                    ref = getattr(record,field_name)
                    if ref and (field_name,ref) in ids:
                        raise ValueError("Duplicate source identifier requires review.")
                    if ref:
                        ids.add((field_name,ref))
                delta = record.amount_paise * (1 if record.direction=="credit" else -1)
                if balance is not None and previous is not None and previous+delta != balance:
                    raise ValueError("Running balance mismatch.")
                if balance is not None:
                    if previous is not None and "running balance" not in result.checks:
                        result.checks.append("running balance")
                    previous = balance
                elif previous is not None:
                    previous += delta
                result.records.append(record)
                count += 1
                sums[record.direction] += record.amount_paise
                result.totals[record.direction] += record.amount_paise
            except (ValueError, IndexError) as exc:
                result.errors.append(f"{where}. {exc}")
        if rule and count == start:
            result.errors.append(f"Sheet {index+1} has an empty table.")
        if not count and not checks:
            continue
        for key,expected in checks.items():
            actual = {"transaction count":count,"opening balance":expected,"closing balance":previous,
                      "total debit":sums["debit"],"total debits":sums["debit"],
                      "total credit":sums["credit"],"total credits":sums["credit"]}[key]
            if actual != expected:
                result.mismatches.append(key)
                result.errors.append(f"Sheet {index+1} has a {key} mismatch.")
            elif key != "opening balance":
                result.checks.append(key)
        # Equal totals cannot distinguish opposite signed interpretations.
        sign_uncertain = (sums["credit"] == sums["debit"] and
                          any(r.direction.startswith("positive") for r in rules.values()))
        verified.append(not sign_uncertain and "transaction count" in checks and any(k.startswith("total debit") for k in checks)
                        and any(k.startswith("total credit") for k in checks)
                        and (plan.document_type!="bank_statement" or {"opening balance","closing balance"}<=checks.keys())
                        and plan.document_type!="unknown")
    if not result.records:
        result.errors.append("No transactions extracted.")
    result.complete = bool(verified) and all(verified) and not result.errors and not getattr(tables, "scanned", [])
    return result
