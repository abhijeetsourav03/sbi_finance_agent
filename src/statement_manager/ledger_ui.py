"""Read-only filters on SBI movements and their approved UPI evidence."""
from datetime import date

import streamlit as st

from .categories import category_parts
from .enrichment import day, money, rupees
from .report import LEDGER_FIELDS
from . import sbi_details


# Display order and help are shared by the grid, column guide and filters.
COLUMNS = {
    "date": ("SBI date", "Transaction date recorded by SBI. Date filters include both endpoints."),
    "narration": ("UPI description", "Payment app description from exact or confirmed links. "
                  "Check Review possible matches for unconfirmed descriptions."),
    "debit": ("Debit", "Rupees leaving the SBI account. A debit can also be a transfer."),
    "credit": ("Credit", "Rupees entering the SBI account. A credit can also be a refund."),
    "balance": ("Balance", "SBI balance after this movement, even when other rows are hidden."),
    "direction": ("Direction", "Debit or credit, determined by the SBI entry."),
    **sbi_details.COLUMNS,
    "suggestion": ("Suggested category", "Provisional until you approve or replace it."),
    "reason": ("Category evidence", "Source of a suggestion or reason for manual review."),
    "category": ("Your category", "Your saved label for this SBI movement. Blank means awaiting review."),
    "main_category": ("Main category", "The broad category, such as Travel in Metro | Travel."),
    "subcategory": ("Subcategory", "The specific label, such as Metro in Metro | Travel."),
    "differences": ("Source differences", "Linked records disagree on these fields. Inspect the individual sources."),
    "match": ("Match", "Exact matches date, amount and direction. References can differ. Confirmed means you approved the link. "
              "Probable has one candidate. Ambiguous has competing links. Unmatched has no available link."),
    "provider": ("UPI app", "App that supplied the linked record. Blank until a link is exact or confirmed."),
    "counterparty": ("Counterparty", "Person or organisation on the other side of the payment."),
    "merchant": ("Merchant", "Business named in the export. The name alone does not establish the purchase purpose."),
    "vpa": ("UPI address", "Virtual payment address (VPA), such as name@bank."),
    "notes": ("Payment notes", "Remarks supplied with the UPI payment."),
    "transaction_time": ("Payment time", "Time recorded by the payment app, with offset when supplied."),
    "status": ("Payment status", "Outcome reported by the app. A blank status means unknown."),
    "payment_method": ("Payment method", "Instrument or account information from the payment app."),
    "provider_tag": ("Provider tag", "Original category supplied by the payment app. Review before accepting."),
    "mcc": ("Merchant code", "Merchant category code (MCC) supplied by the provider."),
    "reference": ("SBI reference", "Reference recorded on the SBI master row."),
    "bank_reference": ("Bank reference in app", "Bank reference included in the UPI export."),
    "upi_reference": ("UPI reference", "Payment network reference used to compare the app and SBI records."),
    "upi_transaction_id": ("UPI transaction ID", "Identifier labelled as a UPI transaction ID by the app."),
    "transaction_id": ("SBI transaction ID", "Unique row identifier in the SBI master."),
    "profile": ("Payment profile", "Local alias selected at import. Folder previews are unassigned."),
    "filename": ("UPI file", "Original filename of the linked export."),
    "sheet": ("Source sheet", "Worksheet or table containing the linked payment."),
    "row_number": ("Source row", "Record position within that source table."),
    "source_record_id": ("App record ID", "Record or order ID assigned by the provider."),
    "observation_id": ("Observation ID", "Local identifier for the specific imported UPI record."),
    "sha256": ("File fingerprint", "SHA-256 digest used to recognise duplicate files."),
}
LABELS = {label: key for key, (label, _) in COLUMNS.items()}
MONEY = {"debit", "credit", "balance"}


def ledger_rows(result):
    rows = []
    for key, bank in result.bank.items():
        i = result.links[key][0] if key in result.links else None
        linked = result.combined(i) if i else {}
        debit, credit = money(bank["debit"]), money(bank["credit"])
        main, sub = category_parts(result.categories.get(key))
        rows.append(dict(suggestion=result.suggestions.get(key), reason=result.reasons.get(key),
                         main_category=main, subcategory=sub, transaction_id=key, date=day(bank["date"]),
                         reference=bank["reference"], match=result.status(key), category=result.categories.get(key),
                         differences=", ".join(result.differences(i)) if i else "",
                         debit=debit or None, credit=credit or None, balance=money(bank["balance"]),
                         direction="Debit" if debit else "Credit",
                         **sbi_details.parse(bank["details"]),
                         **{field: linked.get(field) for field in LEDGER_FIELDS}))
    return rows


def shown(key, value):
    if value is None or value == "":
        return ""
    return rupees(value) if key in MONEY else str(value)


def filtered(rows, selections, dates=(), low=None, high=None, query="", sort=None, descending=False):
    needle = query.strip().casefold()
    matches = []
    for row in rows:
        amount = row["debit"] or row["credit"]
        if dates and not dates[0] <= row["date"] <= dates[1]:
            continue
        if (low is not None and amount < low) or (high is not None and amount > high):
            continue
        if any(values and shown(k, row[k]) not in values for k, values in selections.items()):
            continue
        if needle and not any(needle in shown(k, v).casefold() for k, v in row.items()):
            continue
        matches.append(row)
    if sort:
        present = [r for r in matches if r[sort] not in (None, "")]
        present.sort(key=lambda r: r[sort], reverse=descending)
        matches = present + [r for r in matches if r[sort] in (None, "")]
    return matches


def clear_filters(prefix):
    for name in list(st.session_state):
        if name.startswith(prefix):
            del st.session_state[name]


def render_ledger(result, scope):
    rows = ledger_rows(result)
    prefix = "ledger-" + scope + "-"
    page_key = prefix + "page"

    def control(name):
        return dict(key=prefix + name, on_change=st.session_state.pop, args=(page_key, None))

    search, guide, reset = st.columns([3, 1, 1], vertical_alignment="bottom")
    query = search.text_input("Search ledger", placeholder="Description, merchant, reference or amount",
                              **control("search"))
    with guide.popover("Column guide", width="stretch"):
        st.caption("Blank fields have no linked value. Hover over a column header for its definition.")
        for code, name in sbi_details.CHANNELS.items():
            st.text(f"{code} - {name}")
        for label, explanation in COLUMNS.values():
            st.markdown(f"**{label}**  \n{explanation}")
    reset.button("Clear filters", key="reset-" + scope, on_click=clear_filters, args=(prefix,), width="stretch")
    labels = st.multiselect("Filter columns", list(LABELS), default=["Match", "UPI app", "Direction"],
                            help="Choose any columns. Select multiple values within each column. "
                                 "All active column filters must match.", **control("columns"))
    selections = {}
    for index, label in enumerate(labels):
        if index % 3 == 0:
            boxes = st.columns(3)
        field = LABELS[label]
        options = {shown(field, row[field]) for row in rows}
        selected = boxes[index % 3].multiselect(
            label, sorted(options, key=lambda v: (v == "", v.casefold())),
            format_func=lambda v: v or "(Blanks)", placeholder="All values",
            help=COLUMNS[field][1], **control("values-" + field))
        selections[field] = set(selected)
    period, minimum, maximum = st.columns([2, 1, 1])
    days = [r["date"] for r in rows]
    bounds = (date.fromisoformat(min(days)), date.fromisoformat(max(days)))
    dates = period.date_input("SBI date range", value=bounds, min_value=bounds[0], max_value=bounds[1],
                              format="DD/MM/YYYY", **control("dates"))
    lower = minimum.text_input("Minimum amount (\u20b9)", placeholder="No minimum", **control("low"))
    upper = maximum.text_input("Maximum amount (\u20b9)", placeholder="No maximum", **control("high"))
    try:
        low, high = [money(v.strip()) if v.strip() else None for v in (lower, upper)]
        if any(v is not None and v < 0 for v in (low, high)):
            raise ValueError
    except ValueError:
        st.warning("Enter non-negative rupee amounts in whole paise, for example 1,500.50.")
        return
    if low is not None and high is not None and low > high:
        st.warning("Minimum amount exceeds maximum amount.")
        return
    if len(dates) == 1:
        st.info("Select the end date, or select the same date again for one day.")
        return
    order, direction = st.columns(2)
    sort = order.selectbox("Sort all matching rows by", ["SBI master order", *LABELS], **control("sort"))
    descending = direction.radio("Sort direction", ["Ascending", "Descending"], horizontal=True,
                                 disabled=sort not in LABELS, **control("direction"))
    view = filtered(rows, selections, tuple(d.isoformat() for d in dates),
                    low, high, query, LABELS.get(sort), descending == "Descending")
    debit, credit = (sum(r[k] or 0 for r in view) for k in ("debit", "credit"))
    st.caption(f"{len(view):,} of {len(rows):,} SBI rows  |  Debit {rupees(debit)}  |  Credit {rupees(credit)}"
               "  |  Filters affect only this view. The workbook includes every SBI row.")
    if not view:
        st.info("No SBI rows match. Change a filter or choose Clear filters.")
        return
    pages = (len(view) + 49) // 50
    if st.session_state.get(page_key, 1) > pages:
        st.session_state.pop(page_key)
    page = st.number_input("Ledger page", 1, pages, key=page_key) if pages > 1 else 1
    st.dataframe([{k: shown(k, row[k]) for k in COLUMNS} for row in view[(page-1)*50:page*50]],
                 column_config={k: st.column_config.Column(label, help=help_text, pinned=k == "date",
                                                           width=300 if k == "narration" else None)
                                for k, (label, help_text) in COLUMNS.items()},
                 hide_index=True, alt="Filtered SBI ledger with linked UPI details")
