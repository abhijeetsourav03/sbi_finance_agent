"""Provider-shaped synthetic inputs only."""
from io import BytesIO
from pathlib import Path

import openpyxl
import pymupdf
import pytest
from streamlit.testing.v1 import AppTest

from src.statement_manager.inbox import candidates, receive_local
from src.statement_manager.providers import PAYTM, PHONEPE, recognize
from src.statement_manager.storage import Archive


@pytest.fixture
def store(tmp_path):
    return Archive(tmp_path, "local")


def commit(store, provider, name, data):
    digest, new = store.receive(provider, "Test", name, data)
    assert new
    tables = store.inspect(digest)
    layout = recognize(provider, Path(name).suffix, tables)
    assert store.item(digest)["state"] == "Ready for review"
    assert store.save(digest, layout.config()) == 1
    assert store.save(digest, layout.config()) == 0
    return store.records(digest)[0], store.held(digest)


def test_paytm(store):
    book = openpyxl.Workbook()
    book.active.append(["Summary"])
    sheet = book.create_sheet("Details")
    sheet.append(PAYTM)
    for desc, amount in [("Paid to Example", "-1,200.05"), ("Transferred to self", "22.00"),
                         ("Money blocked for example", "50.00")]:
        sheet.append(["22/02/2025", "10:13:00", desc, "", "", amount, "001234567890", "", "", "", ""])
    buf = BytesIO()
    book.save(buf)
    row, held = commit(store, "Paytm", "statement.xlsx", buf.getvalue())
    assert row["direction"] == "debit" and row["amount_paise"] == 120005
    assert len(list((store.root / "upi/paytm/processed").rglob("*.xlsx"))) == 1
    assert not (store.root / "processed").exists()
    assert row["sheet"] == "Details" and row["upi_reference"] == "001234567890"
    assert store.source_cells(row["observation_id"])[2] == "Paid to Example"
    assert Archive(store.root, "other").source_cells(row["observation_id"]) is None
    assert [h["Row"] for h in held] == [3, 4]


def phonepe():
    return ("Transaction statement\nPeriod\n\n" + ",".join(PHONEPE)
            + "\n2025-01-02,\t09:15,Received from Shop,ABC,000123456789,CREDIT,Account,42.25\n\n"
            "This is an automatically generated test\nVisit https://www.phonepe.com\n"
            "Do not fall prey to fictitious calls\nThe contents of this email\n").encode()


def test_phonepe(store):
    row, held = commit(store, "PhonePe", "sample.csv", phonepe())
    assert not held and row["direction"] == "credit" and row["status"] is None
    assert row["row_number"] == 5 and row["source_record_id"] == "ABC"
    assert row["upi_reference"] == "000123456789" and row["transaction_time"] == "09:15:00"


def test_unexpected_footer_blocks(store):
    digest, _ = store.receive("PhonePe", "Test", "example.csv", phonepe()+b"another row\n")
    with pytest.raises(ValueError, match="Unexpected"):
        store.inspect(digest)
    assert store.records(digest) == []


def card(event, timestamp, status):
    return (f'<div class="outer-cell"><div class="content-cell mdl-typography--body-1">'
            f'{event}<br>{timestamp}<br></div><div class="content-cell mdl-typography--text-right"></div>'
            f'<div class="content-cell mdl-typography--caption">Products:<br>Google Pay<br>'
            f'Details:<br>test<br>{status}<br></div></div>')


@pytest.mark.parametrize("dt", ["Jan 4, 2026, 3:04:05 PM IST", "4 Jan 2026, 15:04:05 IST"])
def test_google(store, dt):
    html = card("Sent \u20b913.09 to Test", dt, "Failed") + card("Opened app", dt, "")
    row, held = commit(store, "Google Pay", "sample.html", html.encode())
    assert row["transaction_time"] == "15:04:05+05:30"
    assert row["amount_paise"] == 1309 and row["direction"] == "debit"
    assert row["status"] == "Failed" and len(held) == 1


def test_supporting_data(store):
    d, _ = store.receive("Google Pay", "A", "other.csv", b"Date,Currency,Reward Amount,Rewards Description\n")
    store.inspect(d)
    assert store.item(d)["state"] == "Supporting file"
    with pytest.raises(ValueError, match="Supporting"):
        store.save(d, {"sheet": "CSV"})


def test_navi(store):
    with pymupdf.open() as doc:
        page = doc.new_page()
        for x, text in [(28,"Date"), (115,"Transaction details"), (354,"Account"), (522,"Amount")]:
            page.insert_text((x, 80), text)
        for x,y,text in [(28,120,"3 Feb 2025"),(28,138,"3:20 PM"),(115,120,"Paid to Test"),
                         (115,138,"UPI txn ID: 000123456789"),(382,120,"Example bank")]:
            page.insert_text((x, y), text)
        # Supply the rupee glyph using a local Windows test font when available.
        font = Path("C:/Windows/Fonts/arial.ttf")
        if not font.exists():
            pytest.skip("PDF fixture requires a rupee-capable font")
        page.insert_text((522,120), "\u20b942.50", fontname="testfont", fontfile=str(font))
        data = doc.tobytes()
    row, held = commit(store, "Navi", "sample.pdf", data)
    assert not held and row["upi_transaction_id"] == "000123456789"
    assert row["amount_paise"] == 4250 and row["transaction_time"] == "15:20:00"


def test_scanner_isolation(store, tmp_path):
    path = tmp_path / "upi/google_pay/legacy/nested/Activity.html"
    path.parent.mkdir(parents=True)
    path.write_bytes(card("Received \u20b920", "4 Jan 2026, 15:04:05 IST", "Completed").encode())
    path.with_suffix(".json").write_text("{}")
    found = candidates(store, "Google Pay")
    assert len(found) == 1
    assert not candidates(Archive(tmp_path, "private"), "Google Pay")
    assert receive_local(store, "Google Pay", "Old", found[0])[1]
    assert not receive_local(store, "Google Pay", "Current", found[0])[1]
    assert candidates(store, "Google Pay") == found and path.exists()
    with pytest.raises(ValueError):
        receive_local(store, "Google Pay", "Old", Path("../bad.csv"))


def test_ui_folder_import(store, tmp_path, monkeypatch):
    monkeypatch.setenv("STATEMENT_ROOT", str(tmp_path))
    monkeypatch.setenv("STATEMENT_OWNER", "local")
    (tmp_path / "upi/phonepe/test.csv").write_bytes(phonepe())
    app = AppTest.from_file(str(Path(__file__).parents[1] / "statement_manager.py"), default_timeout=25)
    app.run()
    app.selectbox(key="provider").select("PhonePe").run()
    app.multiselect[0].set_value(["test.csv"])
    next(b for b in app.button if b.label == "Review folder files").click().run()
    assert not app.exception and not app.error
    assert not store.records(store.history()[0]["digest"])
    next(b for b in app.button if b.label == "Import 1 records").click().run()
    assert not app.exception and not app.error
    assert len(store.records(store.history()[0]["digest"])) == 1


def test_tabular_sources_use_sqlite(store):
    from unittest.mock import patch
    from src.statement_manager.ui.review_ui import collect, sources

    csv = store.root / "upi/phonepe/source.csv"
    csv.write_bytes(phonepe())
    book = openpyxl.Workbook()
    book.active.append(PAYTM)
    book.active.append(["22/02/2025", "10:13:00", "Paid to Example", "", "", "-1,200.05",
                        "001234567890", "", "", "", ""])
    original = store.root / "upi/paytm/source.xlsx"
    book.save(original)
    files = sources(store, [])
    activity = []
    rows = collect(store, files, activity=activity)
    assert len(rows) == 2 and all(x["Storage"] == "SQLite" and not x["Workbook"] for x in activity)
    assert list(store.root.rglob("*.xlsx")) == [original]
    with patch("src.statement_manager.processed.read_tables") as reader:
        assert collect(Archive(store.root, "local"), files) == rows
        reader.assert_not_called()
    csv.write_bytes(phonepe().replace(b"42.25", b"42.26"))
    changed = collect(store, files)
    assert any(r["amount_paise"] == 4226 for r in changed)
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM processed_statements").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM folder_tables").fetchone()[0] == 3


def test_processed_subdirectories_are_excluded(store):
    for name in ("processed", "nested/Processed"):
        dest = store.root / "upi/google_pay" / name
        dest.mkdir(parents=True)
        (dest / "derived.xlsx").write_bytes(b"not input")
    assert not candidates(store, "Google Pay")


def test_legacy_paytm_tags_recovered_without_modifying_originals(store):
    import json
    from hashlib import sha256
    from src.statement_manager.processed import _decode, collect
    from src.statement_manager.workflow import workbook_bytes
    book = openpyxl.Workbook()
    book.active.append(PAYTM)
    book.active.append(["01/01/2025", "10:00", "Paid to metro", "", "",
                        "-10.09", "000123456789", "", "", "Travel", ""])
    buf = BytesIO()
    book.save(buf)
    row, _ = commit(store, "Paytm", "old.xlsx", buf.getvalue())
    digest = row["sha256"]
    assert row.pop("provider_tag") == "Travel"
    output, = (store.root / "upi/paytm/processed").rglob("*.xlsx")
    old = openpyxl.load_workbook(output)
    assert old.active.cell(1, old.active.max_column).value == "provider_tag"
    old.active.delete_cols(old.active.max_column)
    old.save(output)
    before = output.read_bytes()
    with store.connect() as db:
        db.execute("UPDATE observations SET payload=?", (json.dumps(row),))
        db.execute("UPDATE processed_statements SET checksum=?", (sha256(before).hexdigest(),))
    restored, = collect(store, {"old":digest})
    assert restored["provider_tag"] == "Travel"
    assert [restored] == _decode(workbook_bytes(store, digest), store.item(digest))
    assert output.read_bytes() == before
