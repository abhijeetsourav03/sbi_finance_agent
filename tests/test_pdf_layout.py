"""Synthetic repeated-block statements, with no real data or live model calls."""
from unittest.mock import patch

import pymupdf
import pytest
from streamlit.testing.v1 import AppTest

from src.statement_manager.pdf_layout import ROLES, TABLE, HEADER, payment_workbook
from src.statement_manager.providers import recognize
from src.statement_manager.storage import Archive
from src.statement_manager.formats import read_tables

PLAN = {name: i for i, name in enumerate(ROLES)}
SWAPPED = dict(PLAN, time=0, date=1)


def sample(total="10.09", extra="", party="Test Store", reorder=False):
    with pymupdf.open() as doc:
        for n in (1, 2):
            page = doc.new_page()
            lines = ["Transaction statement"]
            if n == 1:
                lines += ["Sent", "INR "+total, "Received", "INR 5"]
            lines += [HEADER]
            fields = ["01 Apr, 2026", "03:22 PM",
                      ("Paid to " if n == 1 else "Received from ")+party,
                      "UPI reference number: 00123456789"+str(n),
                      ("Paid by " if n == 1 else "Paid to ")+"Example Bank 7890",
                      "INR 10.09" if n == 1 else "INR 5"]
            if reorder:
                fields[0], fields[1] = fields[1], fields[0]
            lines.extend(fields)
            if extra:
                lines.append(extra)
            lines.append(f"Page {n} of 2")
            for i, text in enumerate(lines):
                page.insert_text((30, 32+32*i), text)
        return doc.tobytes()


@patch("src.statement_manager.pdf_layout.local_json", return_value=SWAPPED)
def test_approval_and_reuse(ask, tmp_path):
    store = Archive(tmp_path, "local")
    def receive(profile, party):
        return store.receive("Google Pay", profile, "sample.pdf", sample(party=party, reorder=True))[0]
    digest = receive("Primary", "Test Store")
    with pytest.raises(ValueError, match="Qwen"):
        store.inspect(digest)
    ask.assert_not_called()
    tables = store.inspect(digest, ask_pdf=True)
    prompt = ask.call_args.args[0]
    assert all(v not in prompt for v in ("Test Store", "7890", "10.09", "001234567891", "2026"))
    assert tables[TABLE][2][-1] == "2"
    assert not store.payment_plans(store.item(digest))
    config = recognize("Google Pay", ".pdf", tables).config()
    assert store.save(digest, config, proposal=tables) == 2
    debit, credit = store.records(digest)
    assert debit["amount_paise"] == 1009 and debit["direction"] == "debit"
    assert credit["counterparty"] == "Test Store" and credit["direction"] == "credit"
    assert credit["upi_reference"] == "001234567892" and credit["status"] is None
    assert credit["transaction_time"] == "15:22:00"
    assert not store.inspect(receive("Primary", "Another shop")).learned
    with pytest.raises(ValueError, match="Qwen"):
        store.inspect(receive("Earlier", "Third shop"))
    ask.assert_called_once()


@pytest.mark.parametrize("kwargs,plan", [
    ({"total": "10.08"}, SWAPPED), ({"extra": "unexpected text"}, PLAN),
    ({}, dict(PLAN, time=True)), ({}, dict(PLAN, amount=0)),
    ({}, PLAN), ({}, {"code": "untrusted"})])
def test_bad_proposals_and_incomplete_data(kwargs, plan):
    with patch("src.statement_manager.pdf_layout.local_json", return_value=plan):
        with pytest.raises(ValueError):
            read_tables("Google Pay", "test.pdf", sample(reorder=True, **kwargs), ask_pdf=True)


def test_reordered_layout():
    with patch("src.statement_manager.pdf_layout.local_json", return_value=dict(PLAN, time=0, date=1)):
        tables = read_tables("Google Pay", "test.pdf", sample(reorder=True), ask_pdf=True)
    assert tables[TABLE][1][0] == "2026-04-01T15:22:00"


def test_pdf_preview(monkeypatch, tmp_path):
    monkeypatch.setenv("STATEMENT_ROOT", str(tmp_path))
    monkeypatch.setenv("STATEMENT_OWNER", "local")
    with patch("src.statement_manager.pdf_layout.local_json", return_value=SWAPPED) as ask:
        app = AppTest.from_file("../statement_manager.py", default_timeout=20).run()
        app.selectbox(key="provider").set_value("Google Pay").run()
        app.file_uploader[0].upload("example.pdf", sample(reorder=True), "application/pdf")
        app.button[0].click().run()
        ask.assert_not_called()
        assert not app.error and not app.exception
        next(b for b in app.button if "Preview PDF" in b.label).click().run()
        assert not app.exception and not app.error
        next(b for b in app.button if b.label == "Import 2 records").click().run()
        assert not app.exception and not app.error
        assert Archive(tmp_path, "local").history()[0]["n"] == 2
        ask.assert_called_once()


def test_export_preserves_literal_text():
    from io import BytesIO
    from openpyxl import load_workbook
    with patch("src.statement_manager.pdf_layout.local_json", return_value=SWAPPED):
        tables = read_tables("Google Pay", "test.pdf", sample(party="=1+1"), ask_pdf=True)
    sheet = load_workbook(BytesIO(payment_workbook(tables))).active
    assert sheet["G2"].data_type == "s" and sheet["G2"].value == "=1+1"
    assert sheet["E2"].value == "001234567891" and sheet["B2"].data_type == "n"
    assert sheet.max_row == 3


def test_folder_comparison_uses_one_call_for_same_layout(tmp_path):
    from src.statement_manager.ui.review_ui import collect, sources
    archive = Archive(tmp_path, "local")
    for name in ("first", "second"):
        (tmp_path / "upi/google_pay" / (name+".pdf")).write_bytes(sample(party=name, reorder=True))
    files = sources(archive, [])
    with patch("src.statement_manager.pdf_layout.local_json", return_value=SWAPPED) as ask:
        with pytest.raises(ValueError, match="Qwen"):
            collect(archive, files)
        assert len(collect(archive, files, ask_pdf=True)) == 4
        ask.assert_called_once()
    assert archive.history() == []


def test_verified_google_layout_without_ollama(tmp_path):
    from src.statement_manager.ui.review_ui import collect, sources
    store = Archive(tmp_path, "local")
    (tmp_path / "upi/google_pay/test.pdf").write_bytes(sample())
    with patch("src.statement_manager.pdf_layout.local_json") as ask:
        rows = collect(store, sources(store, []))
        assert len(rows) == 2 and rows[0]["amount_paise"] == 1009
        digest, _ = store.receive("Google Pay", "Primary", "test.pdf", sample())
        assert not store.inspect(digest).learned
        with pytest.raises(ValueError, match="total"):
            read_tables("Google Pay", "test.pdf", sample(total="20"), ask_pdf=True)
        with pytest.raises(ValueError, match="Qwen"):
            read_tables("Other", "test.pdf", sample())
        ask.assert_not_called()


def test_enrichment_qwen_retry(tmp_path, monkeypatch):
    from openpyxl import Workbook
    root = tmp_path / "statement_manager"
    monkeypatch.setenv("STATEMENT_ROOT", str(root))
    monkeypatch.setenv("STATEMENT_OWNER", "local")
    Archive(root, "local")
    (root / "upi/google_pay/unfamiliar.pdf").write_bytes(sample(reorder=True))
    (tmp_path / "processed").mkdir()
    book = Workbook()
    book.active.title = "Master Transactions"
    book.active.append(["transaction_id", "date", "details", "reference", "debit", "credit", "balance"])
    book.active.append(["1", "2026-04-01", "UPI/DR/001234567891", "", "10.09", "", "5.00"])
    book.save(tmp_path / "processed/sbi_master_transactions.xlsx")
    with patch("src.statement_manager.pdf_layout.local_json", return_value=SWAPPED) as ask:
        app = AppTest.from_file("../statement_manager.py", default_timeout=20).run()
        app.radio(key="workspace").set_value("SBI enrichment").run()
        app.multiselect[0].select(app.multiselect[0].options[0]).run()
        app.checkbox[0].check().run()
        app.button[0].click().run()
        assert not app.error and not app.exception
        ask.assert_not_called()
        next(b for b in app.button if b.label == "Use local Qwen and compare").click().run()
        assert not app.error and not app.exception and app.metric[1].value == "1"
        ask.assert_called_once()


def test_persisted_pdf_skips_reader_after_restart_and_rename(tmp_path):
    from src.statement_manager.ui.review_ui import collect, sources
    archive = Archive(tmp_path, "local")
    path = tmp_path / "upi/google_pay/original.pdf"
    path.write_bytes(sample(reorder=True))
    activity = []
    with patch("src.statement_manager.pdf_layout.local_json", return_value=SWAPPED) as ask:
        first = collect(archive, sources(archive, []), ask_pdf=True, activity=activity)
        ask.assert_called_once()
    assert activity[0]["Status"] == "Processed"
    path = path.rename(path.with_name("renamed.pdf"))
    archive = Archive(tmp_path, "local")
    with patch("src.statement_manager.processed.read_tables") as reader, \
            patch("src.statement_manager.pdf_layout.local_json") as ask:
        assert collect(archive, sources(archive, []), activity=activity) == first
        reader.assert_not_called()
        ask.assert_not_called()
    assert activity[-1]["Status"] == "Reused"
    path.write_bytes(sample(party="New payee"))
    updated = collect(archive, sources(archive, []), activity=activity)
    assert updated[0]["counterparty"] == "New payee"
    assert activity[-1]["Workbook"] != activity[0]["Workbook"]
    assert archive.history() == []


def test_edited_and_missing_processed_files(tmp_path):
    from pathlib import Path
    from src.statement_manager.ui.review_ui import collect, sources
    archive = Archive(tmp_path, "local")
    (tmp_path / "upi/google_pay/source.pdf").write_bytes(sample())
    files = sources(archive, [])
    activity = []
    rows = collect(archive, files, activity=activity)
    path = Path(activity[0]["Workbook"])
    path.write_bytes(b"modified copy")
    assert collect(archive, files, activity=activity) == rows
    assert path.read_bytes() == b"modified copy" and activity[-1]["Status"].startswith("Rebuilt")
    new = Path(activity[-1]["Workbook"])
    assert new != path
    new.rename(new.with_suffix(".bak"))
    assert collect(archive, files, activity=activity) == rows
    assert Path(activity[-1]["Workbook"]).exists()


def test_profile_import_takes_precedence_and_isolated(tmp_path):
    from src.statement_manager.ui.review_ui import collect, sources
    data = sample()
    path = tmp_path / "upi/google_pay/source.pdf"
    paths = []
    for owner, profile in (("local", "Earlier"), ("other", "Current")):
        store = Archive(tmp_path, owner)
        if owner == "local":
            path.write_bytes(data)
            assert collect(store, sources(store, []))[0]["profile"] == "Unassigned"
        digest, _ = store.receive("Google Pay", profile, "source.pdf", data)
        config = recognize("Google Pay", ".pdf", store.inspect(digest)).config()
        store.save(digest, config)
        with patch("src.statement_manager.processed.read_tables") as reader:
            activity = []
            rows = collect(store, {"source": digest}, activity=activity)
            paths.append(activity[0]["Workbook"])
            assert activity[0]["Status"] == "Reused" and rows[0]["profile"] == profile
            if owner == "local":
                assert collect(store, sources(store, [])) == rows
                with pytest.raises(ValueError, match="twice"):
                    collect(store, sources(store, store.history()))
            with store.connect() as db:
                db.execute("DELETE FROM processed_statements")
            assert collect(store, {"source": digest}, activity=activity) == rows
            assert activity[-1]["Status"] == "Reused SQLite import"
            reader.assert_not_called()
    assert paths[0] != paths[1]


def test_provider_local_extract_and_previous_layout(tmp_path):
    from pathlib import Path
    from src.statement_manager.ui.review_ui import collect, sources
    store = Archive(tmp_path, "local")
    base = tmp_path / "upi/google_pay"
    (base / "source.pdf").write_bytes(sample())
    activity = []
    rows = collect(store, sources(store, []), activity=activity)
    dest = Path(activity[0]["Workbook"])
    assert dest.is_relative_to(base / "processed")
    assert len(sources(store, [])) == 1
    old = tmp_path / "processed/upi/google_pay" / dest.relative_to(base / "processed")
    old.parent.mkdir(parents=True)
    dest.rename(old)
    with patch("src.statement_manager.processed.read_tables") as reader:
        assert collect(store, sources(store, [])) == rows
        reader.assert_not_called()
    assert dest.read_bytes() == old.read_bytes()
