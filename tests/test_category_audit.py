"""Synthetic snapshots only."""
from io import BytesIO

from openpyxl import Workbook, load_workbook
import pytest

from src.statement_manager.categories import assign, load_categories, movement
from src.statement_manager.category_audit import audit, build_audit, check_snapshot
from src.statement_manager.enrichment import master, reconcile
from src.statement_manager.formats import excel_tables
from src.statement_manager.report import workbook
from src.statement_manager.storage import Archive


def fixture(balance="20.03"):
    book = Workbook()
    sheet = book.active
    sheet.title = "Master Transactions"
    sheet.append(["transaction_id", "date", "details", "reference", "debit", "credit", "balance"])
    sheet.append(["01", "2026-01-01", "UPI/DR/000000000001/Test", "", "0.01", "", "10.01"])
    sheet.append(["02", "2026-01-02", "DEP TFR CBDC REDM", "", "", "10.02", balance])
    buf = BytesIO()
    book.save(buf)
    return buf.getvalue()


def test_private_audit_read_only(tmp_path):
    archive = Archive(tmp_path / "statement_manager", "local")
    data = fixture()
    (tmp_path / "processed").mkdir()
    (tmp_path / "processed/sbi_master_transactions.xlsx").write_bytes(data)
    result = reconcile(master(data), [])
    assign(archive, result, ["01"], "Metro | Travel")
    assign(archive, result, ["02"], "metro|travel")
    load_categories(archive, result)
    path = tmp_path / "export.xlsx"
    saved = workbook(result)
    path.write_bytes(saved)
    report = load_workbook(BytesIO(build_audit(tmp_path, path)))
    assert report["Similar labels"].max_row == 2
    assert report["Review"]["B2"].value == "02"
    assert "own-account" in report["Review"]["E2"].value
    assert sum(row[4] for row in list(report["Categories"].values)[1:]) == 0.01
    assert path.read_bytes() == saved
    with archive.connect() as db:
        assert db.execute("SELECT count(*) FROM category_events").fetchone()[0] == 2
    assign(archive, result, ["02"], "Internal transfer")
    with pytest.raises(ValueError, match="Saved decisions"):
        build_audit(tmp_path, path)


@pytest.mark.parametrize("problem", ["missing", "duplicate", "totals", "balance", "hierarchy", "count"])
def test_audit_rejects_inconsistent_exports(problem):
    bank = master(fixture("20.04" if problem == "balance" else "20.03"))
    result = reconcile(bank, [])
    result.categories["01"] = "Metro | Travel"
    tables = excel_tables(workbook(result))
    report = tables["Enriched Transactions"]
    if problem == "missing":
        report.pop()
    elif problem == "duplicate":
        report[2] = report[1]
    elif problem in ("totals", "count"):
        key = "Debit" if problem == "totals" else "Unmatched"
        next(r for r in tables["Reconciliation Summary"] if r[0] == key)[1] = "999"
    elif problem == "hierarchy":
        report[1][report[0].index("Main category")] = "Other"
    with pytest.raises(ValueError):
        check_snapshot(bank, tables, {movement(bank["01"]): "Metro | Travel"})


def test_flags_overlap_without_double_counting():
    bank = master(fixture())
    result = reconcile(bank, [])
    tables = excel_tables(workbook(result))
    rows = check_snapshot(bank, tables, {})
    rows[0].update({"Your category": "Other", "UPI description": "Refund from shop",
                    "Source differences": "transaction_time", "Review required": "True"})
    inventory, _, issues = audit(rows)
    assert sum(row[3] for row in inventory) == 2 and len(issues) == 2
    assert all(word in issues[0][4] for word in ["Source differences", "Generic", "refund"])
    assert "Unassigned" in issues[1][4]
    assert rows[0]["Your category"] == "Other"
