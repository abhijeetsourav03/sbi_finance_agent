"""Synthetic statements only. Never initialize the real local archive in tests."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook
import pymupdf
import pytest
from streamlit.testing.v1 import AppTest

from src.statement_manager.formats import ADAPTERS, read_tables
from src.statement_manager.normalize import paise, suggest
from src.statement_manager.storage import Archive, PROVIDERS, coverage


CSV = b"date,amount,direction,upi_reference\n2025-04-01,10.09,DR,001234\n2025-04-10,3,credit,\n"


@pytest.fixture
def archive(tmp_path):
    return Archive(tmp_path, "owner")


def config(store, digest):
    tables = store.inspect(digest)
    sheet = next(iter(tables))
    return dict(sheet=sheet, header=0, mapping=suggest(tables[sheet][0]), unit="INR", order="DMY")


@pytest.mark.parametrize("provider", PROVIDERS)
def test_generic_file_all_destinations(archive, provider):
    digest, new = archive.receive(provider, "Old mobile", "Export 1.csv", CSV)
    assert new and digest == sha256(CSV).hexdigest()
    path = archive.path(archive.item(digest))
    assert path.name == "Export 1.csv" and path.read_bytes() == CSV
    assert path.is_relative_to(archive.root / PROVIDERS[provider])
    settings = config(archive, digest)
    assert archive.save(digest, settings) == 2
    assert archive.save(digest, settings) == 0
    first, second = archive.records(digest)
    assert first["amount_paise"] == 1009 and first["upi_reference"] == "001234"
    assert first["direction"] == "debit" and first["row_number"] == 2
    assert first["transaction_time"] is None and first["merchant"] is None
    assert second["canonical_transaction_id"] is None and second["status"] is None
    assert first["profile"] == "Old mobile" and first["provider"] == provider
    with archive.connect() as db:
        assert db.execute("SELECT count(*) FROM source_rows").fetchone()[0] == 3


def test_duplicate_and_owners(archive, tmp_path):
    first, _ = archive.receive("BHIM", "Current", "a.csv", CSV)
    again = Archive(tmp_path, "owner")
    assert again.receive("CRED", "Old", "renamed.csv", CSV) == (first, False)
    second, new = again.receive("BHIM", "Current", "a.csv", CSV + b"\n")
    assert new and second != first and len(again.history()) == 2
    assert archive.path(archive.item(first)).read_bytes() == CSV
    other = Archive(tmp_path, "someone else")
    assert other.history() == []
    assert other.receive("BHIM", "Current", "a.csv", CSV)[1]
    assert other.path(other.item(first)) != archive.path(archive.item(first))


@pytest.mark.parametrize("name", ["../file.csv", r"..\file.csv", "NUL.csv", "a.pdf.exe", "x:a.csv"])
def test_filename_guard(archive, name):
    with pytest.raises(ValueError):
        archive.receive("Paytm", "A", name, CSV)


@pytest.mark.parametrize("value", ["-1", "10.003", "NaN", "1e4", "1,2,00", ""])
def test_no_rounding(value):
    with pytest.raises(ValueError):
        paise(value, "INR")
    assert paise("₹1,23,456.09", "INR") == 12345609
    assert paise("1009", "paise") == 1009


def test_mapping_validation_and_atomicity(archive):
    data = b"When;Out;In;Narr\n02/03/2024;5.02;0;A\nbad;3;;B\n01/04/2024;1;2;C\n"
    d, _ = archive.receive("Other bank", "A", "mapped.csv", data)
    c = config(archive, d)
    with pytest.raises(ValueError, match="date"):
        archive.save(d, c)
    c["mapping"] = {"date": 0, "debit": 1, "credit": 2, "narration": 3}
    records, errors = archive.preview(d, archive.inspect(d), c)
    assert records[0].transaction_date.isoformat() == "2024-03-02"
    assert records[0].amount_paise == 502 and set(errors) == {3, 4}
    assert archive.save(d, c) == 0 and archive.records(d) == []
    assert archive.item(d)["state"] == "Validation failed"


def test_sbi_master_columns(archive):
    book = Workbook()
    sheet = book.active
    sheet.title = "Master Transactions"
    book.create_sheet('Empty sheet')
    sheet.append(["date", "debit", "credit", "details", "transaction_id"])
    sheet.append(["2025-01-01", None, 23.01, "Example", "x"])
    sheet.append(["2025-01-02", 12, None, "Shop", "y"])
    data = BytesIO()
    book.save(data)
    d, _ = archive.receive("SBI", "Primary", "sample.xlsx", data.getvalue())
    assert archive.save(d, config(archive, d)) == 2
    a, b = archive.records(d)
    assert a["sheet"] == sheet.title and a["amount_paise"] == 2301
    assert a["source_record_id"] == "x" and b["direction"] == "debit"


def test_text_pdf(archive):
    with pymupdf.open() as doc:
        page = doc.new_page()
        for y in (50, 80, 110):
            page.draw_line((50, y), (410, y))
        for x in (50, 170, 290, 410):
            page.draw_line((x, 50), (x, 110))
        for y, row in [(70, ["date", "amount", "direction"]), (100, ["2025-02-12", "10.01", "CR"])]:
            for x, cell in zip([55, 175, 295], row):
                page.insert_text((x, y), cell)
        d, _ = archive.receive("Other", "A", "grid.pdf", doc.tobytes())
    assert archive.save(d, config(archive, d)) == 1, (archive.inspect(d), archive.item(d)["errors"])
    assert archive.records(d)[0]["amount_paise"] == 1001
    assert archive.records(d)[0]["transaction_date"] == "2025-02-12"


def test_reader_extension(monkeypatch):
    monkeypatch.setitem(ADAPTERS, ("Synthetic", ".csv"), lambda data: {"fake": [["a"]]})
    assert "fake" in read_tables("Synthetic", "test.csv", b"input")


def test_coverage(archive):
    for profile, start, end in [("A", 1, 10), ("A", 2, 4), ("A", 12, 13), ("B", 3, 7)]:
        data = CSV.replace(b"04-01", f"04-{start:02}".encode()).replace(b"04-10", f"04-{end:02}".encode())
        d, _ = archive.receive("Navi", profile, "file.csv", data)
        archive.save(d, config(archive, d))
    spans = coverage(archive.history())
    assert [s["coverage"].split()[0] for s in spans] == ["First", "Overlap", "First", "Possible"]
    assert "2025-04-11" in spans[-1]["coverage"]


def test_errors_are_retained(archive):
    d, _ = archive.receive("CRED", "A", "broken.xlsx", b"bad")
    with pytest.raises(ValueError):
        archive.inspect(d)
    assert archive.item(d)["state"] == "Read error" and not archive.records(d)


def test_app(tmp_path, monkeypatch):
    monkeypatch.setenv("STATEMENT_ROOT", str(tmp_path))
    monkeypatch.setenv("STATEMENT_OWNER", "synthetic")
    app = AppTest.from_file(str(Path(__file__).parents[1] / "statement_manager.py"), default_timeout=25)
    app.run()
    app.selectbox(key="provider").select("Paytm").run()
    app.file_uploader[0].upload("a.csv", CSV, "text/csv")
    app.file_uploader[0].upload("b.csv", CSV, "text/csv")
    app.button[0].click().run()
    assert not app.exception and not app.error and app.warning
    assert app.button[-1].label == "Import 2 records"
    app.button[-1].click().run()
    assert not app.exception and not app.error
    assert app.metric[1].value == "2"
    store = Archive(tmp_path, "synthetic")
    assert len(store.history()) == 1 and store.history()[0]["provider"] == "Paytm"



def test_precision_and_null_time_excel(archive):
    from datetime import date
    from zipfile import ZipFile

    book = Workbook()
    book.active.append(["date", "amount", "direction"])
    book.active.append([date(2025, 4, 9), 12.15, "CR"])
    original, modified = BytesIO(), BytesIO()
    book.save(original)
    with ZipFile(original) as source, ZipFile(modified, "w") as dest:
        for name in source.namelist():
            data = source.read(name)
            if name.endswith("sheet1.xml"):
                data = data.replace(b"12.15", b"12.15000000000000001")
            dest.writestr(name, data)
    d, _ = archive.receive("SBI", "A", "valid.xlsx", original.getvalue())
    assert archive.save(d, config(archive, d)) == 1
    assert archive.records(d)[0]["transaction_time"] is None
    d, _ = archive.receive("SBI", "A", "invalid.xlsx", modified.getvalue())
    assert archive.save(d, config(archive, d)) == 0


def test_invalid_or_missing_fields(archive):
    data = b"date,amount,direction\n2025-01-01,10\n2025-01-02,1,unknown\n2025-01-03,1,dr,extra\n"
    d, _ = archive.receive("Other", "A", "missing.csv", data)
    c = config(archive, d)
    records, errors = archive.preview(d, archive.inspect(d), c)
    assert not records and set(errors) == {2, 3, 4}


def test_changed_archive_fails_closed(archive):
    digest, _ = archive.receive("Paytm", "A", "sample.csv", CSV)
    settings = config(archive, digest)
    archive.path(archive.item(digest)).write_bytes(CSV + b"changed")
    with pytest.raises(ValueError, match="checksum"):
        archive.save(digest, settings)
    assert not archive.records(digest)


def test_app_multi_file_history(tmp_path, monkeypatch):
    monkeypatch.setenv("STATEMENT_ROOT", str(tmp_path))
    monkeypatch.setenv("STATEMENT_OWNER", "synthetic")
    app = AppTest.from_file(str(Path(__file__).parents[1] / "statement_manager.py"), default_timeout=25)
    app.run()
    app.selectbox(key="provider").select("Google Pay").run()
    app.selectbox(key="profile-Google Pay").select_index(1).run()
    app.text_input(key="alias-Google Pay").set_value("Old number").run()
    app.file_uploader[0].upload("first.csv", CSV, "text/csv")
    app.file_uploader[0].upload("second.csv", CSV.replace(b"10.09", b"20.08"), "text/csv")
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert app.metric[0].value == "2"
    store = Archive(tmp_path, "synthetic")
    assert {r["profile"] for r in store.history()} == {"Old number"}
    for row in store.history():
        app.selectbox(key="selected").set_value(row["digest"]).run()
        app.button[-1].click().run()
        assert not app.exception and not app.error
    assert app.metric[1].value == "4"



def test_preserve_status_and_time_and_require_paise(archive):
    data = (b"event_time,amount_paise,direction,status,vpa,notes\n"
            b"2025-01-05T11:15:00+05:30,501,debit,failed,test@example,Example\n")
    d, _ = archive.receive("BHIM", "A", "test.csv", data)
    c = config(archive, d)
    with pytest.raises(ValueError, match="unit"):
        archive.save(d, c)
    c["unit"] = "paise"
    assert archive.save(d, c) == 1
    record = archive.records(d)[0]
    assert record["status"] == "failed" and record["amount_paise"] == 501
    assert record["transaction_time"] == "11:15:00+05:30"
    assert record["notes"] == "Example" and record["vpa"] == "test@example"


def test_unknown_columns_map_manually(archive):
    data = b"Metadata\nWhen,What,How\n05/16/2024,18.01,credit\n"
    d, _ = archive.receive("Other", "A", "custom.csv", data)
    c = dict(sheet="CSV", header=1, mapping={"date": 0, "amount": 1, "direction": 2},
             unit="INR", order="MDY")
    assert archive.save(d, c) == 1
    record = archive.records(d)[0]
    assert record["transaction_date"] == "2024-05-16" and record["amount_paise"] == 1801
