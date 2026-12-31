"""Offline quality checks on a local owner's exported snapshot. Never write to SQLite."""
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from difflib import SequenceMatcher
from io import BytesIO
from itertools import combinations
from pathlib import Path
import re
import sqlite3
from unicodedata import normalize

from openpyxl import Workbook

from .categories import category_parts, checked_label, movement
from .enrichment import master, money
from .formats import excel_tables
from .party import generic_category
from .report import append
from .storage import identity


def token(label):
    return re.sub(r"[\W_]+", "", normalize("NFKC", label).casefold())


def check_snapshot(bank, tables, decisions):
    header, *records = tables["Enriched Transactions"]
    required = set(next(iter(bank.values()))) | {
        "Your category", "Main category", "Subcategory", "Match", "Review required",
        "Source differences", "SBI channel", "Broker platform", "UPI description",
    }
    if len(header) != len(set(header)) or not required <= set(header) or len(records) != len(bank):
        raise ValueError("Check the enriched workbook version, columns and row count.")
    rows = []
    totals = Counter()
    balance = None
    for (key, original), values in zip(bank.items(), records, strict=True):
        row = dict(zip(header, values + [""] * (len(header) - len(values))))
        for field, expected in original.items():
            value = row[field]
            if field in ("debit", "credit", "balance"):
                value = money(value) if value else None
            if value != expected:
                raise ValueError(f"Master mismatch on Excel row {len(rows)+2}, field {field}.")
        label = row["Your category"] or None
        if label != decisions.get(movement(original)):
            raise ValueError("Saved decisions differ from this snapshot. Rebuild and select the new export.")
        main, sub = category_parts(checked_label(label))
        if (main or "", sub or "") != (row["Main category"], row["Subcategory"]):
            raise ValueError("Category hierarchy differs from the approved label.")
        debit, credit = original["debit"] or 0, original["credit"] or 0
        if balance is None:
            balance = original["balance"] + debit - credit
            totals["Opening (derived)"] = balance
        balance += credit - debit
        if balance != original["balance"]:
            raise ValueError(f"Running balance gap at Excel row {len(rows)+2}.")
        totals["Debit"] += debit
        totals["Credit"] += credit
        totals["Closing"] = balance
        rows.append({**row, **original})
    summary = dict(tables["Reconciliation Summary"][1:])
    if any(money(summary[name]) != amount for name, amount in totals.items()):
        raise ValueError("Reconciliation summary totals disagree with SBI.")
    counts = Counter(row["Match"] for row in rows)
    expected_counts = {"SBI transactions": len(rows), "Enriched SBI transactions": counts["Exact"] + counts["Confirmed"]}
    statuses = ("Exact", "Confirmed", "Probable", "Ambiguous", "Unmatched")
    for status in statuses:
        expected_counts[status] = counts[status]
    if set(counts) - set(statuses) or any(
            int(summary[name]) != count for name, count in expected_counts.items()):
        raise ValueError("Reconciliation counts disagree with the ledger.")
    return rows


def audit(rows):
    inventory = defaultdict(Counter)
    parents = defaultdict(set)
    issues = []
    for number, row in enumerate(rows, 2):
        label = row["Your category"]
        main, sub = category_parts(label)
        stats = inventory[label]
        stats["count"] += 1
        stats["debit"] += row["debit"] or 0
        stats["credit"] += row["credit"] or 0
        if sub:
            parents[token(sub)].add(main)
        reasons = []
        if not label:
            reasons.append("Unassigned")
        elif generic_category(main):
            reasons.append("Generic main category")
        if row["Review required"] == "True":
            reasons.append("Source differences" if row["Source differences"] else "Check match")
        # Signals prompt a human check. No direction or merchant implies a treatment.
        text = " ".join([label, row["UPI description"], row.get("UPI notes", ""),
                         row.get("UPI provider_tag", ""), row["details"]])
        if row["Broker platform"] or re.search(r"\b(investments?|stocks?|mutual funds?|redemption|sip)\b", text, re.I):
            reasons.append("Check investment treatment")
        if row["SBI channel"] == "CBDC" or re.search(r"\b(self|internal|own)[\s_-]*(transfers?|accounts?)\b|transferred to self", text, re.I):
            reasons.append("Check own-account transfer")
        if re.search(r"\b(refunds?|refunded|reversals?|reversed|reimburs\w*|splitwise|split bills?)\b", text, re.I):
            reasons.append("Check refund or reimbursement")
        if reasons:
            issues.append([number, row["transaction_id"], row["date"], label, " / ".join(reasons),
                           row["Match"], row["Source differences"], row["details"], row["UPI description"]])
    labels = sorted(inventory, key=str.casefold)
    pairs = []
    for left, right in combinations(filter(bool, labels), 2):
        a, b = token(left), token(right)
        if a and a == b:
            pairs.append([left, right, "Case, punctuation or spacing"])
        elif min(len(a), len(b)) >= 5 and SequenceMatcher(None, a, b).ratio() >= .89:
            pairs.append([left, right, "Similar spelling"])
    overview = []
    for label in labels:
        stats = inventory[label]
        main, sub = category_parts(label)
        overview.append([label, main, sub, stats["count"], Decimal(stats["debit"]) / 100, Decimal(stats["credit"]) / 100,
                         "Multiple main categories" if sub and len(parents[token(sub)]) > 1 else ""])
    return overview, pairs, issues


def build_audit(root, snapshot):
    bank = master((root / "processed/sbi_master_transactions.xlsx").read_bytes())
    database = root / "statement_manager" / (identity("local") + ".sqlite3")
    db = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        decisions = dict(db.execute("SELECT movement, category FROM category_events "
                                    "WHERE event IN (SELECT MAX(event) FROM category_events GROUP BY movement)"))
    finally:
        db.close()
    rows = check_snapshot(bank, excel_tables(snapshot.read_bytes()), decisions)
    overview, pairs, issues = audit(rows)
    book = Workbook()
    book.remove(book.active)
    summary = [["Snapshot", snapshot.name], ["SBI rows checked", len(rows)],
               ["Assigned", sum(bool(r["Your category"]) for r in rows)], ["Review rows", len(issues)],
               ["Similar label pairs", len(pairs)], ["Balance gaps", 0],
               ["Scope", "Review prompts only. No categories changed. Inventory totals in INR."]]
    for title, headers, records in [
        ("Checks", ["Check", "Result"], summary),
        ("Categories", ["Label", "Main", "Subcategory", "Rows", "debit", "credit", "Hierarchy check"], overview),
        ("Similar labels", ["Label A", "Label B", "Reason"], pairs),
        ("Review", ["Ledger row", "SBI ID", "Date", "Category", "Check", "Match", "Source differences",
                    "SBI description", "UPI description"], issues),
    ]:
        sheet = book.create_sheet(title)
        sheet.append(headers)
        for record in records:
            append(sheet, record, headers)
        sheet.freeze_panes = "B2"
        sheet.auto_filter.ref = sheet.dimensions
        for column in sheet.columns:
            sheet.column_dimensions[column[0].column_letter].width = min(65, max(len(str(c.value)) for c in column)+3)
    output = BytesIO()
    book.save(output)
    return output.getvalue()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, nargs="?", default=Path("data/processed/sbi_enriched_transactions.xlsx"))
    args = parser.parse_args()
    root = Path("data")
    data = build_audit(root, args.snapshot)
    path = root / "category_audits" / datetime.now().strftime("category_audit_%Y%m%d_%H%M%S.xlsx")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)
    print(path)
