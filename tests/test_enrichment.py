"""No real statements are needed."""
from io import BytesIO
from decimal import Decimal

from src.statement_manager.formats import excel_tables

from openpyxl import Workbook, load_workbook
import pytest
from streamlit.testing.v1 import AppTest

from src.statement_manager.enrichment import master, reconcile, display, rupees
from src.statement_manager.providers import PHONEPE
from src.statement_manager.report import FIELDS, workbook
from src.statement_manager.storage import Archive
from src.statement_manager.ui.review_ui import collect, sources


def sample(count=1, amount="10.09", duplicate=False):
    book = Workbook()
    sheet = book.active
    sheet.title = "Master Transactions"
    sheet.append(["transaction_id", "date", "details", "reference", "debit", "credit", "balance"])
    for i in range(count):
        sheet.append(["0" if duplicate else str(i), "2025-01-01", "UPI/DR/000123456789", None,
                      amount, None, ["89.91", "79.82"][i]])
    buf = BytesIO()
    book.save(buf)
    return buf.getvalue()


def observation(i="a", **overrides):
    row = dict.fromkeys(FIELDS)
    row.update(observation_id=i, transaction_date="2025-01-01", direction="debit",
               amount_paise=1009, upi_reference="000123456789", narration="=1+2")
    row.update(overrides)
    return row


def test_display():
    assert rupees(12345678) == "\u20b91,23,456.78"
    assert rupees(-1) == "-\u20b90.01"
    row = {"amount_paise": 1009}
    assert display(row) == {"Amount (INR)": "\u20b910.09"} and row["amount_paise"] == 1009


def test_exact_and_duplicate():
    bank = master(sample())
    result = reconcile(bank, [observation(), observation("b")])
    assert result.counts == {"Exact": 1}
    report = load_workbook(BytesIO(workbook(result)))
    assert set(result.observations) == {"a"} and "Duplicate Observations" not in report.sheetnames
    sheet = report.worksheets[0]
    assert sheet.max_row == 2 and sheet["E2"].value == 10.09 and "\u20b9" in sheet["E2"].number_format
    assert next(c for c in sheet[2] if c.value == "=1+2").data_type == "s"
    assert dict(report["Reconciliation Summary"].values)["Opening (derived)"] == 100


@pytest.mark.parametrize("change", [
    dict(transaction_date="2025-01-02"), dict(amount_paise=1008), dict(direction="credit"),
    dict(status="failed"), dict(status="Pending"),
    dict(payment_method="UPI Lite"), dict(status="refunded"), dict(status="reversed")])
def test_incompatible(change):
    result = reconcile(master(sample()), [observation(**change)])
    assert result.status("0") == "Unmatched"
    assert not result.observations and not result.choices
    assert "Unmatched UPI Observations" not in load_workbook(BytesIO(workbook(result))).sheetnames


def test_competing_and_manual():
    bank = master(sample(2))
    items = [observation()]
    assert reconcile(bank, items).counts == {"Ambiguous": 2}
    assert reconcile(bank, items, {"0": "a"}).counts == {"Confirmed": 1, "Unmatched": 1}
    with pytest.raises(ValueError):
        reconcile(bank, items, {"0": "a", "1": "a"})
    assert reconcile(master(sample()), [observation(upi_reference=None)]).counts == {"Exact": 1}


def test_invalid_master():
    with pytest.raises(ValueError):
        master(sample(2, duplicate=True))
    with pytest.raises(ValueError):
        master(sample(amount="0.001"))


def test_workspace(tmp_path, monkeypatch):
    root = tmp_path / "statement_manager"
    archive = Archive(root, "local")
    monkeypatch.setenv("STATEMENT_ROOT", str(root))
    monkeypatch.setenv("STATEMENT_OWNER", "local")
    (tmp_path / "processed").mkdir()
    path = tmp_path / "processed" / "sbi_master_transactions.xlsx"
    original = sample()
    path.write_bytes(original)
    file = root / "upi/phonepe/sample.csv"
    file.write_text(",".join(PHONEPE)+"\n01/01/2025,09:00,Test,ABC,,debit,UPI,10.09\n01/01/2025,10:00,Other,XYZ,,debit,UPI,10.09\n")
    files = sources(archive, [])
    assert not sources(Archive(root, "other"), [])
    assert collect(archive, files)[0]["amount_paise"] == 1009
    app = AppTest.from_file("../statement_manager.py", default_timeout=15).run()
    app.radio(key="workspace").set_value("SBI enrichment").run()
    app.multiselect[0].select(next(iter(files))).run()
    app.checkbox[0].check().run()
    app.button[0].click().run()
    assert not app.exception and not app.error and app.metric[4].value == "1"
    app.selectbox[1].select_index(0).run()
    app.button[1].click().run()
    assert app.metric[2].value == "1"
    assert any("Virtual payment address" in p.value for p in app.markdown)
    next(m for m in app.multiselect if m.label == "Direction").select("Debit").run()
    next(t for t in app.text_input if t.label.startswith("Minimum amount")).input("11").run()
    assert not app.exception and any("No SBI rows match" in i.value for i in app.info)
    app.checkbox[-1].check().run()
    app.button[-1].click().run()
    saved = path.with_name("sbi_enriched_transactions.xlsx")
    assert load_workbook(saved)["Confirmed Matches"].max_row == 2
    app.button[-1].click().run()
    assert app.warning
    next(b for b in app.button if b.label == "Clear filters").click().run()
    assert not app.exception and not next(m for m in app.multiselect if m.label == "Direction").value
    assert any("1 of 1 SBI rows" in c.value for c in app.caption)
    assert not app.exception and not app.error and path.read_bytes() == original


def test_instruments_and_account():
    bank = master(sample())
    for method in ("HDFC Bank", "SBI xxxx1234"):
        result = reconcile(bank, [observation(payment_method=method)], account="4444")
        assert not result.links and not result.choices
    assert reconcile(bank, [observation(payment_method="SBI xxxx4444")], account="4444").links


def test_decision_log(tmp_path):
    first = Archive(tmp_path, "first")
    first.decide("scope", {}, "1", "a")
    again = Archive(tmp_path, "first")
    assert again.decisions("scope") == {"1": "a"}
    assert not again.decisions("other") and not Archive(tmp_path, "second").decisions("scope")
    with pytest.raises(ValueError):
        first.decide("scope", {}, "2", "a")
    again.decide("scope", {"1": "a"}, "1", None)
    assert not first.decisions("scope")


def test_unrelated_number_is_not_an_exact_reference():
    bank = master(sample())
    bank["0"]["details"] = "UPI payment to account 000123456789"
    assert reconcile(bank, [observation(), observation("b", upi_reference=None)]).status("0") == "Ambiguous"


def test_same_day_amount_tie_broken_by_ref():
    bank = master(sample(2))
    bank["1"]["details"] = "UPI/DR/123456789012"
    result = reconcile(bank, [observation(), observation("b", upi_reference="123456789012")])
    assert result.links["0"][0] == "a" and result.links["1"][0] == "b"
    assert result.counts == {"Exact": 2}


def test_excel_precision_artifact_round_trip():
    data = sample(amount=Decimal("64.01"))
    assert excel_tables(data)["Master Transactions"][1][4] == "64.01000000000001"
    bank = master(data)
    assert bank.corrected_cells == [(2, "debit")]
    result = reconcile(bank, [observation(amount_paise=6401)])
    assert result.status("0") == "Exact"
    report = excel_tables(workbook(result))
    assert report["Enriched Transactions"][1][4] == "64.01"
    assert ["Master Transactions row 2", "debit"] in report["Validation Report"]
    assert ["Debit", "64.01"] in report["Reconciliation Summary"]


@pytest.mark.parametrize("amount", ["64.01000000000001", Decimal("64.011"), Decimal("64.01000000000002"),
                                    "1,2,3.45", "1_0", "NaN", "   "])
def test_bad_amount_identifies_cell(amount):
    with pytest.raises(ValueError, match="Master Transactions row 2, debit"):
        master(sample(amount=amount))


def test_inr_text_and_balance_artifact():
    book = load_workbook(BytesIO(sample(amount="\u20b91,23,456.78")))
    book.active["G2"] = Decimal("-64.01")
    buf = BytesIO()
    book.save(buf)
    bank = master(buf.getvalue())
    assert bank.corrected_cells == [(2, "balance")]
    assert bank["0"]["balance"] == -6401 and bank["0"]["debit"] == 12345678


def test_extra_upi_data_cannot_change_sbi_report():
    bank = master(sample(2))
    bank["1"]["details"] = "ATM withdrawal"
    linked = observation(merchant="Verified merchant", notes="Receipt")
    baseline = excel_tables(workbook(reconcile(bank, [linked])))
    result = reconcile(bank, [
        linked,
        observation("extra", amount_paise=2000, merchant="Unrelated"),
        observation("duplicate", merchant="Duplicate"),
        observation("failed", status="failed"),
        observation("unknown", upi_reference=None),
    ])
    report = excel_tables(workbook(result))
    # The same linked movement now has a reference tie-break recorded in Evidence.
    for name in ("Enriched Transactions", "Exact Matches"):
        col = report[name][0].index("Evidence")
        assert report[name][1][col].endswith("UPI reference")
        assert baseline[name][1][col].endswith("unique remaining pair")
        baseline[name][1][col] = report[name][1][col]
    assert report == baseline
    assert set(result.observations) == {"a"}
    assert result.counts == {"Exact": 1, "Unmatched": 1}
    headers, enriched, atm = report["Enriched Transactions"]
    assert "UPI amount (INR)" not in headers
    assert enriched[headers.index("UPI merchant")] == "Verified merchant"
    assert enriched[headers.index("UPI notes")] == "Receipt"
    assert atm[headers.index("Match")] == "Unmatched"
    assert "Held Source Rows" not in report
    assert dict(report["Reconciliation Summary"])["Debit"] == "20.18"


def test_ledger_filters_and_help():
    from src.statement_manager.ui.ledger_ui import COLUMNS, ledger_rows, filtered
    bank = master(sample(2))
    bank["1"].update(date="2025-01-02", debit=None, credit=209)
    result = reconcile(bank, [observation(provider="PhonePe", merchant="Test shop")])
    rows = ledger_rows(result)
    a, b = rows
    assert list(COLUMNS)[:2] == ["date", "narration"] and "details" not in COLUMNS
    assert set(a) == set(b) == set(COLUMNS) and all(h for _, h in COLUMNS.values())
    assert filtered(rows, {"provider": {""}}) == [b]
    assert filtered(rows, {"match": {"Unmatched", "Exact"}, "direction": {"Debit"}}) == [a]
    assert filtered(rows, {}, low=209, high=209) == [b]
    assert filtered(rows, {}, dates=("2025-01-02", "2025-01-02")) == [b]
    assert filtered(rows, {}, query="SHOP") == [a]
    assert filtered(rows, {}, sort="balance") == [b, a]
    assert filtered(rows, {}, sort="credit", descending=True) == [b, a]
    assert rows == [a, b] and len(result.bank) == 2


def test_combined_sources_preserve_evidence_and_sbi_totals():
    first = observation(provider="Paytm", merchant="Store", filename="original.xlsx")
    second = observation("b", provider="Google Pay", vpa="store@bank", notes="Order", filename="other.csv")
    for items in ([first, second], [second, first]):
        result = reconcile(master(sample()), items)
        assert result.counts == {"Exact": 1}
        from src.statement_manager.ui.ledger_ui import ledger_rows
        row, = ledger_rows(result)
        assert row["merchant"] == "Store" and row["vpa"] == "store@bank" and row["notes"] == "Order"
        tabs = excel_tables(workbook(result))
        headers, values = tabs["Enriched Transactions"]
        assert values[headers.index("UPI source count")] == "2"
        assert values[headers.index("UPI merchant")] == "Store"
        assert values[headers.index("UPI vpa")] == "store@bank"
        assert len(tabs["Exact Matches"]) == 3
        assert dict(tabs["Reconciliation Summary"])["Debit"] == "10.09"
        assert not first["vpa"] and not second["merchant"]


def test_conflicting_sources_and_unverified_matches():
    from src.statement_manager.categories import group_key
    a = observation(provider="A", merchant="One")
    b = observation("b", provider="B", merchant="Two")
    result = reconcile(master(sample()), [a, b])
    assert group_key(result, "0")[1] == "Check sources"
    assert result.differences("a") == ["merchant"]
    assert result.combined("a")["merchant"] == "One | Two"
    a["payment_method"], b["payment_method"] = "SBI xxxx1234", "SBI xxxx9876"
    assert reconcile(master(sample()), [a, b]).status("0") == "Ambiguous"
    a["payment_method"] = b["payment_method"] = None
    a["upi_reference"] = b["upi_reference"] = None
    assert reconcile(master(sample()), [a, b]).status("0") == "Ambiguous"


def test_group_decisions_are_specific_persistent_and_reversible(tmp_path):
    from src.statement_manager.categories import assign, groups, load_categories
    store = Archive(tmp_path, "owner")
    bank = master(sample(2))
    for k in bank:
        bank[k]["details"] = "UPI/DR/00012345678"+k+"/Sample Shop/Bank"
    result = reconcile(bank, [])
    assert list(groups(result).values()) == [["0", "1"]]
    assign(store, result, ["1"], "Weekly groceries")
    with pytest.raises(ValueError):
        assign(store, result, ["0", "1"], "Stale selection")
    with pytest.raises(ValueError):
        assign(store, result, ["0"], "  ")
    updated = reconcile(bank, [observation()])
    assert load_categories(Archive(tmp_path, "owner"), updated) == ["Weekly groceries"]
    assert updated.categories == {"1": "Weekly groceries"}
    assert list(groups(updated).values()) == [["0"]]
    headers, first, second = excel_tables(workbook(updated))["Enriched Transactions"]
    assert not first[headers.index("Your category")]
    assert second[headers.index("Your category")] == "Weekly groceries"
    assert not load_categories(Archive(tmp_path, "other"), result)
    assert not result.categories
    assign(store, updated, ["1"], None)
    load_categories(store, updated)
    assert not updated.categories
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM category_events").fetchone()[0] == 2


def enter_new_category(app, value, label="Category"):
    # AppTest serializes only listed options. Simulate the browser's "Add" choice
    # for both the input event and the following rerun (e.g. clicking Save).
    box = next(b for b in app.selectbox if b.label == label)
    assert box.proto.accept_new_options
    box.options.append(value)
    box.select(value).run()
    for box in app.selectbox:
        if box.proto.accept_new_options and box.value and box.value not in box.options:
            box.options.append(box.value)


def test_group_ui_assign_and_reopen(tmp_path, monkeypatch):
    root = tmp_path / "statement_manager"
    monkeypatch.setenv("STATEMENT_ROOT", str(root))
    monkeypatch.setenv("STATEMENT_OWNER", "local")
    (tmp_path / "processed").mkdir()
    book = load_workbook(BytesIO(sample(2)))
    for n in (2, 3):
        book.active.cell(n, 3).value = f"UPI/DR/00012345678{n}/Store/Bank"
    path = tmp_path / "processed/sbi_master_transactions.xlsx"
    book.save(path)
    app = AppTest.from_file("../statement_manager.py", default_timeout=15).run()
    app.radio(key="workspace").set_value("SBI enrichment").run()
    app.checkbox[0].check().run()
    app.button[0].click().run()
    app.toggle[0].set_value(True).run()
    assert not app.exception
    picker = next(m for m in app.multiselect if m.label.startswith("Apply to"))
    assert len(picker.value) == 2
    picker.unselect("0").run()
    enter_new_category(app, "Test |")
    assert app.button(key="save-category").disabled
    assert not any("button.focus()" in h.proto.body for h in app.get("html"))
    enter_new_category(app, "Test label")
    assert any("button.focus()" in h.proto.body for h in app.get("html"))
    assert not app.button(key="save-category").disabled
    app.button(key="save-category").click().run()
    assert not app.exception and not app.error
    from src.statement_manager.categories import load_categories
    result = reconcile(master(path.read_bytes()), [])
    assert load_categories(Archive(root, "local"), result) == ["Test label"]
    assert result.categories == {"1": "Test label"}

    category_box, = [s for s in app.selectbox if s.label == "Category"]
    assert category_box.options == ["Test label"] and category_box.proto.accept_new_options
    category_box.select("Test label").run()
    assert any("button.focus()" in h.proto.body for h in app.get("html"))
    assert not app.button(key="save-category").disabled
    app.button(key="save-category").click().run()
    assert not app.exception and not app.error
    load_categories(Archive(root, "local"), result)
    assert result.categories == {"0": "Test label", "1": "Test label"}


def test_group_similar_approved_payees_but_separate_directions():
    from src.statement_manager.categories import groups
    bank = master(sample(2))
    bank["1"]["details"] = "UPI/DR/123456789012"
    items = [observation(vpa="Alex@bank"), observation("b", upi_reference="123456789012", vpa="alex@bank")]
    assert list(groups(reconcile(bank, items)).values()) == [["0", "1"]]
    bank["1"].update(debit=None, credit=1009, details="UPI/CR/123456789012")
    items[1]["direction"] = "credit"
    assert len(groups(reconcile(bank, items))) == 2


def test_multiple_sources_only_link_after_confirmation():
    bank = master(sample(2))
    items = [observation(provider="A", notes="Receipt"), observation("b", provider="B", merchant="Store")]
    assert reconcile(bank, items).counts == {"Ambiguous": 2}
    result = reconcile(bank, items[::-1], {"0": "a"})
    assert result.counts == {"Confirmed": 1, "Unmatched": 1}
    assert len(excel_tables(workbook(result))["Confirmed Matches"]) == 3


def test_subcategory_first_label(tmp_path):
    from src.statement_manager.categories import assign, load_categories
    from src.statement_manager.ui.ledger_ui import ledger_rows, filtered
    store = Archive(tmp_path, "owner")
    result = reconcile(master(sample()), [observation(narration="Paid to Bengaluru metro")])
    for bad in ("Metro |", "| Travel", "Metro | Travel | Extra"):
        with pytest.raises(ValueError):
            assign(store, result, ["0"], bad)
    assign(store, result, ["0"], "metro | travel")
    assert load_categories(store, result) == ["metro | travel"]
    rows = ledger_rows(result)
    assert filtered(rows, {"main_category": {"travel"}}) == rows
    assert rows[0]["subcategory"] == "metro"
    headers, values = excel_tables(workbook(result))["Enriched Transactions"]
    assert values[headers.index("Main category")] == "travel"
    assert values[headers.index("Subcategory")] == "metro"
    assert values[headers.index("Your category")] == "metro | travel"


def test_tagged_review_in_app(tmp_path, monkeypatch):
    from src.statement_manager.categories import load_categories
    from src.statement_manager.providers import PAYTM
    root = tmp_path / "statement_manager"
    store = Archive(root, "local")
    monkeypatch.setenv("STATEMENT_ROOT", str(root))
    monkeypatch.setenv("STATEMENT_OWNER", "local")
    (tmp_path / "processed").mkdir()
    (tmp_path / "processed/sbi_master_transactions.xlsx").write_bytes(sample())
    book = Workbook()
    book.active.append(PAYTM)
    book.active.append(["01/01/2025", "10:00", "Paid to Bengaluru metro", "", "",
                        "-10.09", "000123456789", "", "Office commute", "Travel", ""])
    book.save(root / "upi/paytm/example.xlsx")
    app = AppTest.from_file("../statement_manager.py", default_timeout=15).run()
    app.radio(key="workspace").set_value("SBI enrichment").run()
    app.multiselect[0].select(next(iter(sources(store, [])))).run()
    app.checkbox[0].check().run()
    app.button[0].click().run()
    assert not app.exception and any("Review automatically" in e.label for e in app.expander)
    result = reconcile(master(sample()), collect(store, sources(store, [])))
    assert not load_categories(store, result)
    assert result.suggestions == {"0":"Travel"}
    headers, row = excel_tables(workbook(result))["Enriched Transactions"]
    assert row[headers.index("UPI description")] == "Paid to Bengaluru metro"
    assert not row[headers.index("Your category")] and row[headers.index("Suggested category")] == "Travel"
    app.toggle[0].set_value(True).run()
    assert all(e.label != "Transaction evidence" for e in app.expander)
    assert all(b.label != "Read original folder row" for b in app.button)
    assert any("Paid to Bengaluru metro" in option for s in app.selectbox
               if s.label == "Similar transactions" for option in s.options)
    group = next(frame.value for frame in app.dataframe if "Match reason" in frame.value.columns)
    assert list(group.columns[:6]) == ["Date", "Amount", "Direction", "SBI description", "UPI description", "SBI meaning"]
    assert group.iloc[0]["UPI source count"] == 1
    assert group.iloc[0]["UPI amount"] == rupees(1009)
    assert {"SBI reference", "UPI reference", "Review guidance", "Category evidence", "Balance"} <= set(group.columns)
    assert group.iloc[0]["UPI description"] == "Paid to Bengaluru metro"
    assert group.iloc[0]["UPI notes"] == "Office commute"
    assert group.iloc[0]["Suggested category"] == "Travel"
    assert group.iloc[0]["Amount"] == rupees(1009)
    next(b for b in app.button if b.label == "Approve suggested category").click().run()
    assert not app.error and not app.exception
    assert load_categories(store, result) == ["Travel"]
    assert not result.suggestions and result.categories == {"0":"Travel"}


def test_conflicting_and_approved_category_evidence(tmp_path):
    from src.statement_manager.categories import load_categories, assign
    store = Archive(tmp_path, "test")
    bank = master(sample(2))
    bank["1"]["details"] = "UPI/DR/123456789012"
    items = [observation(provider="A", vpa="same@bank", provider_tag="Travel"),
             observation("b", provider="B", vpa="same@bank", upi_reference="123456789012")]
    result = reconcile(bank, items)
    assign(store, result, ["0"], "Metro | Travel")
    load_categories(store, result)
    assert result.suggestions == {"1": "Metro | Travel"}
    items[1]["provider_tag"] = "Meals"
    load_categories(store, result)
    assert not result.suggestions and "Conflicting" in result.reasons["1"]
    items.append(observation("c", provider="C", provider_tag="Travel", upi_reference="123456789012"))
    result = reconcile(bank, items)
    load_categories(store, result)
    assert not result.suggestions and "differences" in result.reasons["1"]
    assert result.categories == {"0": "Metro | Travel"}


def test_amount_threshold_exact_paise_and_equality():
    from src.statement_manager.categories import split_amounts
    amounts = {"a":49999, "b":50000, "c":50001}
    assert split_amounts(amounts, "500") == (50000, ["a","b"], ["c"])
    assert split_amounts(amounts, "500.00", equal_in_upper=True) == (50000, ["a"], ["b","c"])
    assert split_amounts(amounts, "499.99") == (49999, ["a"], ["b","c"])
    for invalid in ("500.001", "-1", "", "0", "ABC"):
        with pytest.raises(ValueError):
            split_amounts(amounts, invalid)


def test_atomic_split_failure(tmp_path):
    from src.statement_manager.categories import assign, assign_split, load_categories
    archive = Archive(tmp_path, "test")
    result = reconcile(master(sample(2)), [])
    for label in ("travel", "Metro |", ""):
        with pytest.raises(ValueError):
            assign_split(archive, result, ["0"], ["1"], "Travel", label)
    assign(archive, result, ["1"], "Already changed")
    with pytest.raises(ValueError, match="another session"):
        assign_split(archive, result, ["0"], ["1"], "Travel", "Other")
    load_categories(archive, result)
    assert result.categories == {"1": "Already changed"}


def test_split_group_ui_preserves_exception(tmp_path, monkeypatch):
    from src.statement_manager.categories import load_categories
    root = tmp_path / "statement_manager"
    monkeypatch.setenv("STATEMENT_ROOT", str(root))
    monkeypatch.setenv("STATEMENT_OWNER", "local")
    (tmp_path / "processed").mkdir()
    path = tmp_path / "processed/sbi_master_transactions.xlsx"
    book = load_workbook(BytesIO(sample(2)))
    sheet = book.active
    sheet.append(["2", "2025-01-01", "", None, "50", None, "39.90"])
    sheet["E3"] = "10.10"
    sheet["G3"] = "79.81"
    sheet["G4"] = "29.81"
    for n in range(2, 5):
        sheet.cell(n, 3).value = f"UPI/DR/00012345678{n}/Store/Bank"
    book.save(path)
    app = AppTest.from_file("../statement_manager.py", default_timeout=15).run()
    app.radio(key="workspace").set_value("SBI enrichment").run()
    app.checkbox[0].check().run()
    app.button[0].click().run()
    app.toggle[0].set_value(True).run()
    assert all(s.label != "Inspect transaction evidence" for s in app.selectbox)
    table = next(f.value for f in app.dataframe if "Match reason" in f.value.columns)
    assert table["UPI description"].tolist() == [""] * 3
    assert table["Party"].tolist() == ["Store"] * 3
    picker = next(m for m in app.multiselect if m.label.startswith("Apply to"))
    assert len(picker.value) == 3
    picker.unselect("2").run()
    assert not any(box.label == "SBI row to explain" for box in app.selectbox)
    assert table["SBI narration reference"].tolist() == ["000123456782", "000123456783", "000123456784"]
    assert table.iloc[2]["SBI description"] == "UPI/DR/000123456784/Store/Bank"
    assert "Unified Payments Interface" in table.iloc[2]["SBI meaning"]
    assert table.iloc[2]["SBI transaction ID"] == "2"
    next(t for t in app.toggle if t.label == "Split by amount").set_value(True).run()
    next(t for t in app.text_input if t.label.startswith("Amount threshold")).input("10.09").run()
    enter_new_category(app, "Metro | Travel", "Lower group category")
    enter_new_category(app, "Top up", "Higher group category")
    next(b for b in app.button if b.label == "Save both categories").click().run()
    assert not app.exception and not app.error
    result = reconcile(master(path.read_bytes()), [])
    load_categories(Archive(root, "local"), result)
    assert result.categories == {"0": "Metro | Travel", "1": "Top up"}
    assert "Top up" in excel_tables(workbook(result))["Enriched Transactions"][2]


def test_comparison_separates_possible_and_confirmed_descriptions():
    from src.statement_manager.ui.ledger_ui import ledger_rows
    from src.statement_manager.ui.review_ui import comparison_row
    bank = master(sample())
    obs = observation(upi_reference=None, narration="Paid to Bengaluru Metro")
    candidate = comparison_row(obs)
    assert list(candidate)[0] == "UPI description" and "SBI description" not in candidate
    assert candidate["UPI description"] == obs["narration"]
    for approvals, expected in [({}, ""), ({"0": "a"}, obs["narration"])]:
        result = reconcile(bank, [obs, observation("b", upi_reference=None)], approvals)
        assert (ledger_rows(result)[0]["narration"] or "") == expected
        headers, row = excel_tables(workbook(result))["Enriched Transactions"]
        assert row[headers.index("UPI description")] == expected


def test_paytm_details_drive_groups_across_sources():
    from src.statement_manager.categories import groups
    bank = master(sample(2))
    bank["0"]["details"] += "/PG Gateway/Bank"
    bank["1"]["details"] = "UPI/DR/123456789012/Another Gateway/Bank"
    a = observation(provider="Paytm", narration="Paid to Bengaluru Metro")
    b = observation("b", provider="Paytm", upi_reference="123456789012",
                    narration="PAID  TO Bengaluru metro")
    other = observation("c", provider="Google Pay", narration="Paid to gateway", vpa="example@bank")
    assert groups(reconcile(bank, [other, a, b])) == {
        ("Debit", "Transaction Details", "paid to bengaluru metro"): ["0", "1"]}
    b["narration"] = "Paid to Grocery Store"
    assert len(groups(reconcile(bank, [a, b]))) == 2
    b["upi_reference"] = None
    assert len(groups(reconcile(bank, [a, b]))) == 2


def test_context_does_not_convert_coincidences_into_links():
    from src.statement_manager.context import context_for
    from src.statement_manager.categories import suggest_categories
    bank = master(sample(2))
    bank["1"].update(details="UPI/REF/000123456789/CR", debit=None, credit=500, balance=9491)
    payment = observation(provider="Paytm", narration="Paid to Sample Shop")
    credit = observation("b", provider="Paytm", direction="credit", amount_paise=500,
                         status="pending", narration="Refund from Sample Shop", upi_reference="123456789012")
    unrelated = observation("c", amount_paise=600, upi_reference="123456789013")
    excluded = observation("d", amount_paise=500, payment_method="SBI xxxx9999")
    records = [payment, credit, unrelated, excluded]
    result = reconcile(bank, records, account="1234")
    suggest_categories(result)
    assert result.counts == {"Exact": 1, "Unmatched": 1}
    assert "1" not in result.suggestions
    others, evidence = context_for(result, "1", records, "1234")
    assert len(others) == 1 and others[0]["Shown because"] == "Shared reference"
    assert [o["Relation"] for o in evidence] == ["Context only", "Context only"]
    assert "Different direction" in evidence[0]["Checks"]
    assert "Different reference" in evidence[1]["Checks"]
    from src.statement_manager.context import review_sources
    assert review_sources(result, bank, records, "1234") == {"1": [credit]}
    assert evidence[1]["Transaction Details"] == credit["narration"]
    headers, _, saved = excel_tables(workbook(result))["Enriched Transactions"]
    assert not saved[headers.index("UPI description")]


def test_distinct_references_do_not_imply_a_shared_purpose():
    from src.statement_manager.categories import groups
    bank = master(sample(2))
    for k, row in bank.items():
        row.update(details=f"UPI/REF/00012345678{k}/CR", debit=None, credit=1009)
    result = reconcile(bank, [observation()])
    assert len(groups(result)) == 2


def test_review_context_distinguishes_candidates_from_links():
    from src.statement_manager.context import context_for
    bank = master(sample())
    items = [observation(upi_reference=None), observation("b", upi_reference=None)]
    for approved, expected in [({}, "Unconfirmed candidate"), ({"0":"a"}, "Confirmed")]:
        result = reconcile(bank, items, approved)
        _, evidence = context_for(result, "0", items)
        assert evidence[0]["Relation"] == expected


@pytest.mark.parametrize("text,amount,reference", [
    ("Refund from Sample Shop", "+10.09", "000999999999"),
    ("Transferred to Self, State Bank Of India - 1234", "10.09", "000123456789"),
])
def test_paytm_credit_in_group(tmp_path, monkeypatch, text, amount, reference):
    from src.statement_manager.providers import PAYTM
    root = tmp_path / "statement_manager"
    store = Archive(root, "local")
    monkeypatch.setenv("STATEMENT_ROOT", str(root))
    monkeypatch.setenv("STATEMENT_OWNER", "local")
    (tmp_path / "processed").mkdir()
    bank = load_workbook(BytesIO(sample()))
    bank.active["C2"] = "UPI/REF/000123456789/CR"
    bank.active["E2"] = None
    bank.active["F2"] = "10.09"
    bank.save(tmp_path / "processed/sbi_master_transactions.xlsx")
    book = Workbook()
    book.active.append(PAYTM)
    book.active.append(["01/01/2025", "10:00", text, "", "", amount, reference, "", "Sample note", "Tag", ""])
    book.save(root / "upi/paytm/example.xlsx")
    app = AppTest.from_file("../statement_manager.py", default_timeout=15).run()
    app.radio(key="workspace").set_value("SBI enrichment").run()
    app.multiselect[0].select(next(iter(sources(store, [])))).run()
    app.checkbox[0].check().run()
    app.button[0].click().run()
    app.toggle[0].set_value(True).run()
    assert not app.exception and not app.error
    frame = next(f.value for f in app.dataframe if "Match reason" in f.value.columns)
    row = frame.iloc[0]
    assert row["Match"] == "Exact"
    assert "unique remaining pair" in row["Match reason"]
    if text.startswith("Transferred"):
        assert "SBI supplied direction" in row["Match reason"]
    assert row["UPI description"] == text
    assert row["UPI notes"] == "Sample note"


def test_multiple_context_sources_exclude_linked_and_opposite_direction():
    from src.statement_manager.context import review_sources
    bank = master(sample(2))
    bank["1"]["details"] = "UPI/DR/000123456787"
    items = [observation(), observation("b", upi_reference="999999999999"),
             observation("c", upi_reference="888888888888"), observation("d", direction="credit")]
    assert review_sources(reconcile(bank, items), bank, items) == {"1": items[1:3]}


def test_sbi_narration_fields_in_ledger_and_export():
    from src.statement_manager.ui.ledger_ui import ledger_rows, filtered
    bank = master(sample(2))
    bank["0"]["details"] = ("WDL TFR  UPI/DR/000123456789/Test/airp/store1/ABC\n"
                            " 0   0012345678901 AT 00123 SAMPLE BRANCH")
    bank["1"].update(details="DEP TFR UPI/REF/000123456789/CR 001234567\n 8902 AT 00123 SAMPLE BRANCH",
                     debit=None, credit=500)
    result = reconcile(bank, [])
    first, second = ledger_rows(result)
    assert first["sbi_institution"] == "Airtel Payments Bank"
    assert first["sbi_party"] == "Test" and first["sbi_address"] == "store1"
    assert first["sbi_remarks"] == "ABC0" and first["sbi_operation_meaning"] == "Debit"
    assert first["sbi_branch_code"] == "00123" and first["sbi_branch"] == "SAMPLE BRANCH"
    assert second["sbi_identifier"] == "0012345678902"
    assert second["sbi_operation"] == "REF/CR" and second["sbi_party"] is None
    assert len(filtered([first, second], {"sbi_number":{"000123456789"}})) == 2
    sheets = excel_tables(workbook(result))
    for sheet in ("Enriched Transactions", "Unmatched SBI Transactions"):
        headers, a, b = sheets[sheet]
        assert a[headers.index("SBI narration reference")] == "000123456789"
        assert b[headers.index("SBI branch code")] == "00123"
        assert a[headers.index("details")] == bank["0"]["details"]
    assert not result.links and not result.categories


def test_sbi_narration_uncertainty_and_other_channels():
    from src.statement_manager.sbi_details import parse
    unknown = parse("CEMTEX DEP UPI/DRC/12 345/Other")
    assert unknown["sbi_operation_meaning"] == "Unverified" and not unknown["sbi_number"]
    assert "Other" in unknown["sbi_unparsed"]
    assert parse("WDL TFR UPI/DR/123456789012/Shop/ZZZZ/id")["sbi_institution"] is None
    assert parse("DEP TFR NEFT*SBIN0000123*000012345678*Sample")["sbi_ifsc"] == "SBIN0000123"
    assert parse("DEP TFR IMPS/000123456789/0001")["sbi_number"] == "000123456789"
    assert parse("ATM WDL ATM CASH")["sbi_channel"] == "ATM"
    assert parse("misc 123456789012")["sbi_number"] is None


def test_unique_pair_skips_tiebreakers(monkeypatch):
    from src.statement_manager import enrichment
    monkeypatch.setattr(enrichment, "break_ties", lambda *args: pytest.fail("Not a tie"))
    result = reconcile(master(sample()), [observation(upi_reference="999999999999")])
    assert result.links["0"] == ("a", "Exact", "Same date, amount and direction, unique remaining pair")


def test_reverse_tie_reference_wins_over_merchant():
    bank = master(sample(2))
    bank["0"]["details"] = "UPI/DR/111111111111/Metro"
    result = reconcile(bank, [observation(merchant="Metro")])
    assert result.status("0") == "Unmatched"
    assert result.links["1"][2].endswith("UPI reference")


def test_tied_details_and_remaining_pair_are_order_independent():
    bank = master(sample(2))
    bank["0"]["details"] = "UPI/DR/Metro"
    bank["1"]["details"] = "UPI/DR"
    items = [observation(merchant="Metro", upi_reference=None), observation("b", upi_reference=None)]
    for order in (items, items[::-1]):
        result = reconcile(bank, order)
        assert result.links["0"][0] == "a" and result.links["0"][2].endswith("merchant")
        assert result.links["1"][0] == "b"
    items[1]["merchant"] = "Metro"
    assert reconcile(bank, items).counts == {"Ambiguous": 2}


def unsigned_book():
    from src.statement_manager.providers import PAYTM
    book = Workbook()
    book.active.append(PAYTM)
    for text, amount, ref in [
        ("Paid to Example", "-1.00", "000000000001"),
        ("Transferred to Self, State Bank Of India - 1234", "10.09", "000123456789"),
        ("Money blocked for Example", "10.09", "000123456789"),
        ("Transferred to Self", "10.09", "111111111111"),
        ("Transferred to Self", "10.08", "000123456789"),
    ]:
        book.active.append(["01/01/2025", "17:37:33", text, "", "State Bank Of India - 80",
                            amount, ref, "", "Note", "# Self Transfer", ""])
    buf = BytesIO()
    book.save(buf)
    return buf.getvalue()


@pytest.mark.parametrize("imported", [True, False])
def test_resolve_unsigned_paytm_with_sbi_only_at_comparison(tmp_path, imported):
    from src.statement_manager.providers import recognize
    from src.statement_manager.ui.category_ui import descriptions
    archive = Archive(tmp_path, "local")
    data = unsigned_book()
    if imported:
        digest, _ = archive.receive("Paytm", "Old profile", "example.xlsx", data)
        layout = recognize("Paytm", ".xlsx", archive.inspect(digest))
        assert archive.save(digest, layout.config()) == 1
        files = {"Paytm": digest}
    else:
        (tmp_path / "upi/paytm/example.xlsx").write_bytes(data)
        files = sources(archive, [])
    assert len(collect(archive, files)) == 1
    bank = master(sample())
    bank["0"].update(details="UPI/CR/000123456789/EXAMPLE", credit=1009, debit=None)
    activity = []
    records = collect(archive, files, bank=bank, activity=activity)
    assert len(records) == 2 and "1 self-transfer" in activity[0]["Status"]
    result = reconcile(bank, records)
    i, status, proof = result.links["0"]
    assert status == "Exact" and "direction from SBI" in proof
    obs = result.combined(i)
    assert obs["direction"] == "credit" and obs["provider_tag"] == "# Self Transfer"
    assert obs["row_number"] == 3 and obs["transaction_time"] == "17:37:33"
    assert descriptions(result, result.links["0"], obs)["Transaction Details"].startswith("Transferred to Self,")
    assert len(excel_tables(workbook(result))["Enriched Transactions"]) == 2
    assert len(collect(archive, files)) == 1
    if imported:
        assert len(archive.records(digest)) == 1 and len(archive.held(digest)) == 4
    # Reusing the same cache with another ledger must never reuse its direction.
    assert collect(archive, files, bank=master(sample()))[-1]["direction"] == "debit"
    assert len(collect(archive, files, bank=master(sample(2)))) == 1
    bank["0"]["date"] = "2025-01-02"
    assert len(collect(archive, files, bank=bank)) == 1


def test_unsigned_payment_cannot_move_to_another_bank_row():
    bank = master(sample(2))
    bank["1"]["details"] = "UPI/DR/999999999999"
    items = [observation(direction_from_sbi="0"), observation("b", upi_reference=None)]
    result = reconcile(bank, items, {"0": "b"})
    assert result.status("1") == "Unmatched"
    with pytest.raises(ValueError):
        reconcile(bank, items, {"1": "a"})


@pytest.mark.parametrize("invalid", [1009.0, "1009", True, 0, -1])
def test_reconciliation_rejects_non_integer_or_invalid_paise(invalid):
    with pytest.raises(ValueError, match="integer paise"):
        reconcile(master(sample()), [observation(amount_paise=invalid)])


def test_integer_bank_amounts_preserve_zero_and_blank():
    book = load_workbook(BytesIO(sample(amount="0.01")))
    book.active["G2"] = 0
    output = BytesIO()
    book.save(output)
    bank = master(output.getvalue())
    row = bank["0"]
    assert row["debit"] == 1 and row["credit"] is None and row["balance"] == 0
    result = reconcile(bank, [observation(amount_paise=1)])
    assert result.status("0") == "Exact"
    saved = excel_tables(workbook(result))
    assert saved["Enriched Transactions"][1][4:7] == ["0.01", "", "0"]
    assert ["Opening (derived)", "0.01"] in saved["Reconciliation Summary"]


def test_master_builder_uses_integer_paise_until_export(tmp_path, monkeypatch):
    from src import master_transaction_builder as builder
    date = "2025-01-01"
    row = dict(date=date, details="UPI/DR/000123456789", reference="", debit=Decimal("64.01"),
               credit=None, balance="-0.01")
    statement = dict(filename="example.xlsx", records=[row], first_date=date, last_date=date, row_count=1)
    other = dict(statement, filename="other.xlsx", records=[dict(row, debit="64.010")])
    frame, review = builder.build_master([statement, other])
    assert review.empty and len(frame) == 1
    assert all(str(frame[c].dtype) == "Int64" for c in builder.MONEY_FIELDS)
    assert frame.debit.iloc[0] == 6401 and frame.balance.iloc[0] == -1
    monkeypatch.setattr(builder, "OUTPUT_DIR", tmp_path)
    path = tmp_path / "master.xlsx"
    monkeypatch.setattr(builder, "MASTER_PATH", path)
    builder.save_master(frame, review, [statement, other])
    bank = master(path.read_bytes())
    assert not bank.corrected_cells
    assert next(iter(bank.values()))["debit"] == 6401
    with pytest.raises(ValueError, match="Fractional paise"):
        builder.build_master([dict(statement, records=[dict(row, debit="64.011")])])

@pytest.mark.parametrize("change,reason", [
    (dict(transaction_date="2025-01-02"), "on this date"),
    (dict(amount_paise=1008), "no matching amount"),
    (dict(direction="credit"), "opposite direction"),
    (dict(payment_method="SBI xxxx2222"), "Different account"),
    (dict(status="failed"), "Check status"),
])
def test_match_explanations_for_missing_payment(change, reason):
    result = reconcile(master(sample()), [observation(**change)], account="1111")
    assert result.status("0") == "Unmatched"
    assert reason in result.match_reasons["0"]
    assert not result.observations


def test_match_explanations_for_ties_and_exclusions():
    bank = master(sample(2))
    items = [observation()]
    tied = reconcile(bank, items)
    assert "Tie unresolved" in tied.match_reasons["0"]
    assert tied.match_checks["0"][3][-1] == "2 SBI rows / 1 payment"
    manual = reconcile(bank, items, {"1": "a"})
    assert "manually confirmed" in manual.match_reasons["1"]
    assert "already linked" in manual.match_reasons["0"]
    bank["1"]["details"] = "UPI/DR/999999999999"
    resolved = reconcile(bank, items)
    assert "UPI reference" in resolved.match_reasons["0"]
    assert "already linked" in resolved.match_reasons["1"]
    bank["1"]["details"] = "ATM withdrawal"
    assert "No UPI marker" in reconcile(bank, items).match_reasons["1"]
    assert "No UPI records" in reconcile(bank, []).match_reasons["0"]


def test_party_recognition_across_groups_and_profiles(tmp_path):
    from src.statement_manager.categories import assign, load_categories
    bank = master(sample(2))
    bank["1"]["details"] = "UPI/DR/123456789012"
    items = [observation(provider="Paytm", narration="Paid to City Metro"),
             observation("b", provider="B", merchant="CITY   METRO", upi_reference="123456789012")]
    result = reconcile(bank, items)
    store = Archive(tmp_path, "local")
    assign(store, result, ["0"], "Metro | Travel")
    load_categories(store, result)
    assert result.suggestions == {"1": "Metro | Travel"}
    assert "party" in result.reasons["1"]
    load_categories(Archive(tmp_path, "other"), result)
    assert not result.suggestions
    bank["1"].update(credit=1009, debit=None)
    items[1]["direction"] = "credit"
    result = reconcile(bank, items)
    load_categories(store, result)
    assert not result.suggestions


def test_local_party_recognition_is_batched_and_provisional(monkeypatch):
    from src.statement_manager import party
    from src.statement_manager.categories import suggest_categories
    bank = master(sample(2))
    for key, row in bank.items():
        row["details"] = f"UPI/DR/00012345678{key}/City Metro/HDFC/secret"
    result = reconcile(bank, [])
    calls = []
    def mock(prompt, schema, model):
        calls.append(prompt)
        assert "secret" not in prompt and "00012345678" not in prompt
        assert schema["required"] == ["0"]
        return {"0": "Travel"}
    monkeypatch.setattr(party, "local_json", mock)
    cache = {}
    for _ in range(2):
        suggest_categories(result)
        party.suggest_local_parties(result, cache, "test")
        assert result.suggestions == {"0": "Travel", "1": "Travel"}
        assert not result.categories and not result.links
    assert len(calls) == 1
    assert all("Local model" in reason for reason in result.reasons.values())


@pytest.mark.parametrize("response", [{"0": "=1+1"}, {"9": "Travel"}, {"0": 99}, []])
def test_invalid_party_model_output(monkeypatch, response):
    from src.statement_manager import party
    monkeypatch.setattr(party, "local_json", lambda *a, **kw: response)
    with pytest.raises(ValueError):
        party.classify_batch(["Test Metro"], "test")


def test_same_party_tag_suggests_only_for_untagged_debit():
    from src.statement_manager.categories import suggest_categories
    bank = master(sample(2))
    bank["1"]["details"] = "UPI/DR/123456789012"
    items = [observation(provider="Paytm", narration="Paid to City Metro", provider_tag="Travel"),
             observation("b", merchant="City Metro", upi_reference="123456789012")]
    result = reconcile(bank, items)
    suggest_categories(result)
    assert result.suggestions == {"0": "Travel", "1": "Travel"}
    assert "another debit" in result.reasons["1"] and not result.categories


def test_review_party_ai_opt_in_and_approval(tmp_path, monkeypatch):
    from src.statement_manager import party
    from src.statement_manager.categories import load_categories
    root = tmp_path / "statement_manager"
    monkeypatch.setenv("STATEMENT_ROOT", str(root))
    monkeypatch.setenv("STATEMENT_OWNER", "local")
    (tmp_path / "processed").mkdir()
    book = load_workbook(BytesIO(sample()))
    book.active["C2"] = "UPI/DR/000123456789/City Metro/HDFC/store"
    path = tmp_path / "processed/sbi_master_transactions.xlsx"
    book.save(path)
    calls = []
    def classify(names, model):
        calls.append(names)
        return ["Transport"]
    monkeypatch.setattr(party, "classify_batch", classify)
    app = AppTest.from_file("../statement_manager.py", default_timeout=15).run()
    app.radio(key="workspace").set_value("SBI enrichment").run()
    app.checkbox[0].check().run()
    app.button[0].click().run()
    assert not calls
    next(w for w in app.checkbox if "unfamiliar debit" in w.label).check().run()
    app.toggle[0].set_value(True).run()
    assert calls == [["City Metro"]] and not app.exception
    frame = next(f.value for f in app.dataframe if "Match reason" in f.value.columns)
    assert frame.iloc[0]["Suggested category"] == "Transport"
    result = reconcile(master(path.read_bytes()), [])
    assert not load_categories(Archive(root, "local"), result)
    next(b for b in app.button if b.label == "Approve suggested category").click().run()
    assert not app.error and not app.exception
    assert load_categories(Archive(root, "local"), result) == ["Transport"]


@pytest.mark.parametrize("name,expected", [
    ("ZEPTO MA", "Groceries"), ("Zepto", "Groceries"), (" BlinkIt ", "Groceries"),
    ("Swiggy Ltd", "Food delivery"), ("Swiggy Instamart", "Groceries"),
    ("Uber", "Transportation"), ("Netflix", "Entertainment"),
    ("Big Basket Private Limited", "Groceries"), ("D-Mart", "Groceries"),
    ("Zepto MA Services", None), ("Uber Eats", None), ("Blink", None),
])
def test_dictionary_sbi_debit(name, expected):
    from src.statement_manager.categories import suggest_categories
    from src.statement_manager.party import unknown_businesses
    bank = master(sample())
    bank["0"]["details"] = f"UPI/DR/000123456789/{name}/HDFC/store"
    result = reconcile(bank, [])
    suggest_categories(result)
    assert result.suggestions.get("0") == expected
    assert result.status("0") == "Unmatched" and not result.categories
    if expected:
        assert result.reasons["0"] == "Merchant dictionary"
        assert not unknown_businesses(result)


def test_merchant_dictionary_respects_approval_tag_and_credit(tmp_path):
    from src.statement_manager.categories import assign, load_categories
    archive = Archive(tmp_path, "test")
    bank = master(sample())
    item = observation(provider="Paytm", narration="Paid to Blinkit")
    result = reconcile(bank, [item])
    load_categories(archive, result)
    assert result.suggestions == {"0": "Groceries"}
    headers, row = excel_tables(workbook(result))["Enriched Transactions"]
    assert row[headers.index("Suggested category")] == "Groceries"
    assert row[headers.index("Category evidence")] == "Merchant dictionary"
    assert not row[headers.index("Your category")]
    item["provider_tag"] = "Household"
    load_categories(archive, result)
    assert result.suggestions == {"0": "Household"}
    assign(archive, result, ["0"], "Electronics")
    load_categories(archive, result)
    assert result.categories == {"0": "Electronics"} and not result.suggestions
    bank["0"].update(debit=None, credit=1009, details="UPI/CR/000123456789/Blinkit/HDFC/store")
    result = reconcile(bank, [])
    load_categories(archive, result)
    assert not result.suggestions and not result.categories


def test_expanded_merchant_catalog_covers_all_categories():
    from src.statement_manager.party import MERCHANT_CATEGORIES, BUSINESS_ENDINGS, merchant_category
    assert len(set(MERCHANT_CATEGORIES.values())) >= 48
    for name, category in MERCHANT_CATEGORIES.items():
        assert merchant_category(name.upper()) == category
    for ending, category in BUSINESS_ENDINGS.items():
        assert merchant_category("Example " + ending) == category


@pytest.mark.parametrize("name,expected", [
    ("Zomato M", "Food delivery"), ("Domino's Pizza", "Dining"),
    ("BMRCL", "Public transport"), ("IRCTC", "Rail travel"),
    ("Airtel Broadband", "Mobile and internet"), ("BESCOM", "Electricity"),
    ("H&M", "Clothing and footwear"), ("1mg", "Pharmacy"),
    ("Corner Supermarket", "Groceries"), ("Example Veterinary Clinic", "Pet care"),
    ("Example Clinic", "Healthcare"), ("Example Sports", "Sports"),
    ("Example Pharmacy Pvt. Ltd.", "Pharmacy"), ("Udemy", "Education"),
    ("Coursera", "Education"), ("OpenAI", "Software and cloud"),
    ("Example Mutual Fund", "Investment platform"),
    ("Paytm", None), ("Razorpay", None), ("Google P", None), ("Amazon Pay", None),
    ("Example Pharmacy Road", None), ("name@bank Pharmacy", None), ("Rahul", None),
])
def test_expanded_categories_are_provisional_for_debits_only(name, expected):
    from src.statement_manager.categories import suggest_categories
    bank = master(sample())
    payment = observation(merchant=name)
    result = reconcile(bank, [payment])
    suggest_categories(result)
    assert result.suggestions.get("0") == expected and not result.categories
    bank["0"].update(credit=1009, debit=None, details="UPI/CR/000123456789")
    result = reconcile(bank, [dict(payment, direction="credit")])
    suggest_categories(result)
    assert not result.suggestions and not result.categories


def test_change_only_selected_rows_across_merchant_groups(tmp_path, monkeypatch):
    from src.statement_manager.categories import assign, load_categories
    root = tmp_path / "statement_manager"
    monkeypatch.setenv("STATEMENT_ROOT", str(root))
    monkeypatch.setenv("STATEMENT_OWNER", "local")
    (tmp_path / "processed").mkdir()
    book = load_workbook(BytesIO(sample(2)))
    sheet = book.active
    sheet["C2"] = "UPI/DR/000123456789/Shop/ABCD"
    sheet["C3"] = "UPI/DR/000123456780/Cafe/ABCD"
    sheet.append(["2", "2025-01-02", "UPI/CR/000123456781/Person/ABCD", None, None, "10", "89.82"])
    path = tmp_path / "processed/sbi_master_transactions.xlsx"
    book.save(path)
    store = Archive(root, "local")
    result = reconcile(master(path.read_bytes()), [])
    assign(store, result, ["0", "1", "2"], "Miscellaneous")
    app = AppTest.from_file("../statement_manager.py", default_timeout=15).run()
    app.radio(key="workspace").set_value("SBI enrichment").run()
    app.checkbox[0].check().run()
    app.button[0].click().run()
    app.toggle[0].set_value(True).run()
    app.toggle[1].set_value(True).run()
    next(s for s in app.selectbox if s.label == "Filter by current category").select("Miscellaneous").run()
    assert not app.exception
    direction = next(s for s in app.selectbox if s.label == "Payment direction")
    assert len(direction.options) == 2
    picker = next(m for m in app.multiselect if m.label.startswith("Apply to"))
    assert not picker.value and len(picker.options) == 2
    picker.select("1").run()
    enter_new_category(app, "Dining")
    next(b for b in app.button if b.label == "Save category").click().run()
    assert not app.exception and not app.error
    load_categories(store, result)
    assert result.categories == {"0": "Miscellaneous", "1": "Dining", "2": "Miscellaneous"}


def test_saved_miscellaneous_is_preserved_without_spreading(tmp_path):
    from src.statement_manager.categories import assign, load_categories
    store = Archive(tmp_path, "test")
    bank = master(sample(2))
    bank["1"]["details"] = "UPI/DR/123456789012"
    items = [observation(provider="Paytm", narration="Paid to RR BIKE RENTAL Central",
                         provider_tag="#\U0001f504 Miscellaneous")]
    items.append(dict(items[0], observation_id="b", upi_reference="123456789012"))
    result = reconcile(bank, items)
    assign(store, result, ["0"], "Miscellaneous")
    load_categories(store, result)
    assert result.categories == {"0": "Miscellaneous"}
    assert result.suggestions == {"1": "Vehicle rental"}
    assign(store, result, ["0"], "Weekend | Travel")
    load_categories(store, result)
    assert result.suggestions == {"1": "Weekend | Travel"}


def test_specific_tag_wins_over_generic_but_conflicts_need_review():
    from src.statement_manager.categories import suggest_categories
    items = [observation(provider="A", provider_tag="Miscellaneous"),
             observation("b", provider="B", provider_tag="Travel")]
    result = reconcile(master(sample()), items)
    suggest_categories(result)
    assert result.suggestions == {"0": "Travel"}
    assert "provider_tag" in result.differences("a")
    items.append(observation("c", provider="C", provider_tag="Meals"))
    result = reconcile(master(sample()), items)
    suggest_categories(result)
    assert not result.suggestions and result.reasons["0"] == "Check source differences"


def test_sbi_wallet_hints_follow_bank_direction():
    from src.statement_manager.sbi_details import parse, review_hint

    load = parse("WDL TFR CBDC SBIDB01234 LOAD 000\n 0000000001 AT 00001 TEST")
    assert load["sbi_identifier"] == "0000000000001"
    assert load["sbi_unparsed"] == "SBIDB01234"
    assert "into a Digital Rupee wallet" in review_hint(load, debit=True)
    redeem = parse("DEP TFR CBDC SBIDB987 REDM")
    assert "returned" in review_hint(redeem, debit=False)
    for fields, debit in [(load, False), (redeem, True), (parse("CBDC OTHER"), True)]:
        assert "Internal Transfer" not in review_hint(fields, debit=debit)
    assert "does not confirm" in review_hint(parse("UPI/REF/000123456789/CR"), debit=False)
    assert "unassigned" in review_hint(parse("UNKNOWN"), debit=True)


@pytest.mark.parametrize("name,brand", [
    ("Next Billion Tech Pvt Ltd", "Groww"), ("Nextbillion Technology Private Limited", "Groww"),
    ("Groww Invest Tech Pvt. Ltd.", "Groww"), ("RKSV Securities India Pvt Ltd", "Upstox"),
    ("Angel Broking Limited", "Angel One"), ("Moneylicious Securities Pvt Ltd", "Dhan"),
    ("Zerodha Brokin G", "Zerodha"), ("PhonePe Wealth Broking", "PhonePe Invest"),
    ("INDstocks Private Limited", "INDmoney"), ("JM Financial Services Ltd", "BlinkX"),
])
def test_broker_aliases_in_review_and_workbook(name, brand):
    from src.statement_manager.categories import suggest_categories
    from src.statement_manager.ui.category_ui import review_row
    result = reconcile(master(sample()), [observation(narration="Paid to " + name)])
    suggest_categories(result)
    row = review_row(result, "0")
    assert row["Broker platform"] == brand
    assert name in row["Broker evidence"] and row["UPI description"] == "Paid to " + name
    assert row["Suggested category"] == "Investment platform" and not result.categories
    headers, values = list(load_workbook(BytesIO(workbook(result))).worksheets[0].values)
    assert values[headers.index("Associated broker entity")] == row["Associated broker entity"]
    assert values[headers.index("Broker platform")] == brand


@pytest.mark.parametrize("details,brand", [
    ("DEP TFR NEFT*ICIC0001234*REF123*NEXTBILLION TE  C", "Groww"),
    ("DEP TFR IMPS/000123456789/ABC-123 456-ZERODHA /123", "Zerodha"),
    ("DEP TFR IMPS/000123456789/ABC-XX123-GROWW IN/IMPS", "Groww"),
])
def test_broker_credit_is_not_assumed_income(details, brand):
    from src.statement_manager.categories import suggest_categories
    from src.statement_manager.party import broker_details
    bank = master(sample())
    bank["0"].update(debit=None, credit=1009, details=details)
    result = reconcile(bank, [])
    suggest_categories(result)
    platform, _, evidence = broker_details(result, "0")
    assert platform == brand
    if brand == "Groww":
        assert evidence.startswith("Possible")
    assert not result.suggestions and not result.categories


def test_broker_names_do_not_match_generic_terms_or_override_conflicts():
    from src.statement_manager.categories import suggest_categories
    from src.statement_manager.party import broker_details, merchant_category
    for name in ("Dhan", "Next Billion", "PhonePe", "Paytm", "Share market", "Groww Store", "groww@bank"):
        assert merchant_category(name) is None
    bank = master(sample())
    bank["0"]["details"] = "UPI/DR/000123456789/GROWW IN/ICIC"
    result = reconcile(bank, [observation(merchant="Zerodha")])
    suggest_categories(result)
    assert broker_details(result, "0")[0] is None and not result.suggestions
    assert "Conflicting broker names" in result.reasons["0"]
