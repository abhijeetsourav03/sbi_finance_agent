"""Review groups in the current comparison, including unmatched SBI movements."""
from hashlib import sha256
import os

import streamlit as st

from .. import sbi_details
from ..context import bank_values
from .ledger_ui import COLUMNS as LEDGER_COLUMNS
from ..report import LEDGER_FIELDS, enriched_row
from ..party import party_name, suggest_local_parties, unknown_businesses
from ..categories import assign, assign_split, category_parts, checked_label, groups, paytm_details, split_amounts
from ..enrichment import day, rupees


def descriptions(result, link, obs):
    details = paytm_details(result, link[0]) if link else []
    return {"Transaction Details": " | ".join(details) or obs.get("narration") or "",
            "UPI reference": obs.get("upi_reference") or "", "UPI notes": obs.get("notes") or ""}


SBI_LABELS = {
    "details": "SBI description", "source_file": "SBI source file", "excel_row": "SBI source row",
    "sequence": "SBI sequence", "daily_txn_no": "Daily transaction number", "daily_source_count": "Daily source count",
}
UPI_LABELS = {"UPI " + field: LEDGER_COLUMNS[field][0] for field in LEDGER_FIELDS if field != "narration"}


def review_row(result, key):
    bank = result.bank[key]
    fields = enriched_row(result, key)
    channel = fields["SBI channel"]
    meanings = [fields["SBI posting meaning"], sbi_details.CHANNELS.get(channel), fields["SBI operation meaning"]]
    link = result.links.get(key)
    payment = result.combined(link[0]) if link else {}
    row = {
        "Date": day(bank["date"]),
        "Amount": rupees(bank["debit"] or bank["credit"]),
        "Direction": "Debit" if bank["debit"] else "Credit",
        "SBI description": bank["details"],
        "UPI description": fields["UPI description"] or "",
        "SBI meaning": " / ".join(filter(None, meanings)) or "Unrecognized narration",
        "Party": party_name(result, key),
        "Broker platform": fields["Broker platform"],
        "Associated broker entity": fields["Associated broker entity"],
        "Broker evidence": fields["Broker evidence"],
        "SBI remarks": fields["SBI remarks"],
        "UPI notes": fields["UPI notes"] or "",
        "Suggested category": fields["Suggested category"],
        "Your category": fields["Your category"],
        "Category evidence": fields["Category evidence"],
        "Review guidance": sbi_details.review_hint(
            {"sbi_channel": channel, "sbi_operation": fields["SBI operation"]}, debit=bool(bank["debit"])),
        "Match": fields["Match"],
        "Match reason": result.match_reasons[key],
        "UPI date": payment.get("transaction_date"),
        "UPI amount": rupees(payment["amount_paise"]) if payment.get("amount_paise") else None,
        "UPI direction": payment.get("direction"),
    }
    # Keep the remaining workbook fields, including additional SBI master columns.
    for name, value in bank_values(bank).items():
        if name != "date":
            label = SBI_LABELS.get(name) or (LEDGER_COLUMNS[name][0] if name in LEDGER_COLUMNS else "SBI " + name)
            row[label] = value
    for name, value in fields.items():
        if name not in bank:
            label = UPI_LABELS.get(name, name)
            row.setdefault(label, str(value) if name == "UPI row_number" and value is not None else value)
    return row


def review_table(rows, title, *, pin=False):
    config = {label: st.column_config.Column(help=hint) for label, hint in LEDGER_COLUMNS.values()}
    config["Associated broker entity"] = st.column_config.TextColumn(
        width=280, help="Company associated with this platform. The original payment may show a former name.")
    config["Broker evidence"] = st.column_config.TextColumn(
        width=240, help="Verify shortened names and check your broker ledger for the actual purpose.")
    for label in ("Date", "Amount"):
        config[label] = st.column_config.TextColumn(width=105, pinned=pin)
    for label in ("SBI description", "UPI description", "SBI meaning", "Review guidance", "Match reason"):
        config[label] = st.column_config.TextColumn(width=320)
    st.dataframe(rows, hide_index=True, width="stretch", row_height=72, column_config=config, alt=title)


def payment_label(row, key):
    text = " ".join((row["UPI description"] or row["Party"] or "No UPI details").split())
    if len(text) > 65:
        text = text[:62] + "..."
    return f'{row["Date"]} / {row["Amount"]} / {text} / SBI ID {key}'


def category_input(label, labels, key, *, focus_token=None):
    value = st.selectbox(
        label, labels, index=None, key=key, accept_new_options=True,
        placeholder="Search saved categories or type a new one",
        on_change=_request_save_focus if focus_token else None, args=(focus_token,),
    )
    try:
        return checked_label(value)
    except ValueError as exc:
        st.warning(str(exc))
        return None


def review_split(archive, result, labels, token, selected, amounts, rows):
    if len(selected) < 2:
        st.info("Select at least two payments to split this group.")
        return
    values = {k: amounts[k] for k in selected}
    smallest, largest = min(values.values()), max(values.values())
    if smallest == largest:
        st.info("All selected payments have the same amount. Turn off the split to categorize them manually.")
        return
    threshold = st.text_input("Amount threshold (\u20b9)", key="cut-"+token,
                              placeholder="500.00", max_chars=32,
                              help=f"Selected amounts range from {rupees(smallest)} to {rupees(largest)}.")
    if not threshold.strip():
        st.caption(f"Enter a cutoff for the selected payments, which range from {rupees(smallest)} to {rupees(largest)}.")
        return
    inclusive = st.checkbox("Put payments exactly at the threshold in the higher group", key="upper-"+token)
    try:
        limit, lower, upper = split_amounts(values, threshold, equal_in_upper=inclusive)
    except ValueError as exc:
        st.warning(str(exc))
        return
    boundary = rupees(limit)
    headings = (f"Below {boundary}", f"{boundary} and above") if inclusive else (
        f"Up to and including {boundary}", f"Above {boundary}")
    categories = []
    st.caption("Choose a saved category or type a new one, for example Metro | Travel. "
               "Only the selected payments will change.")
    for side, (column, keys, heading) in enumerate(zip(st.columns(2), (lower, upper), headings)):
        with column:
            st.text(heading)
            st.caption(f"{len(keys)} payments / {rupees(sum(values[k] for k in keys))}")
            if not keys:
                continue
            review_table([rows[k] for k in keys], heading)
            prefix = "Lower" if not side else "Higher"
            widget = f"{side}-{token}"
            categories.append(category_input(f"{prefix} group category", labels, "split-label-"+widget))
    if not lower or not upper:
        st.info("Adjust the threshold so each group has at least one payment.")
        return
    if st.button("Save both categories", disabled=not all(categories), key="both-"+token):
        try:
            assign_split(archive, result, lower, upper, *categories)
        except ValueError as exc:
            st.error(str(exc))
            return
        st.session_state["category_notice"] = (
            f"Saved both categories for {len(selected)} payments. Rebuild the workbook to export changes.")
        st.rerun()


def _request_save_focus(token):
    st.session_state["category_focus_request"] = token


def _focus_save_button():
    # Streamlit can keep buttons disabled briefly while a rerun finishes.
    # Only static application code is passed to the browser.
    # Change the script for consecutive edits so Streamlit runs it again.
    revision = st.session_state.get("category_focus_revision", 0) + 1
    st.session_state["category_focus_revision"] = revision
    st.html("""
        <script>
        // Focus request REVISION
        (() => {
            const deadline = performance.now() + 1500;
            function focusSave() {
                const button = document.querySelector(".st-key-save-category button");
                if (button && !button.disabled) {
                    button.focus();
                } else if (performance.now() < deadline) {
                    requestAnimationFrame(focusSave);
                }
            }
            requestAnimationFrame(focusSave);
        })();
        </script>
    """.replace("REVISION", str(revision)), unsafe_allow_javascript=True)


def review_categories(archive, result, labels, scope):
    focus_request = st.session_state.pop("category_focus_request", None)
    st.subheader("Categorize similar transactions")
    st.caption(f"{len(result.categories):,} of {len(result.bank):,} SBI rows categorized. "
               "Only selected rows change. Future payments stay unassigned.")
    notice = st.session_state.pop("category_notice", None)
    if notice:
        st.success(notice)
    names = unknown_businesses(result)
    if names and st.checkbox(f"Check {len(names)} unfamiliar debit parties with local AI", key="parties-"+scope,
                             help="Only party names go to local Ollama. Suggestions require your approval."):
        model = os.getenv("STATEMENT_PARTY_MODEL", "qwen3:4b")
        cache = st.session_state.setdefault(f"party-cache-{scope}-{model}", {})
        status = st.empty()

        def progress(done, total):
            status.progress(done / total, text=f"Checking party names locally with {model}. {done} of {total} checked.")
        try:
            suggest_local_parties(result, cache, model, progress)
        except ValueError:
            st.warning("Party recognition could not finish. Check local Ollama and STATEMENT_PARTY_MODEL. "
                       "Existing suggestions are still available.")
        finally:
            status.empty()
    pending = len(result.bank) - len(result.categories)
    st.caption(f"Provisional suggestions: {len(result.suggestions):,} / "
               f"Need your input: {pending-len(result.suggestions):,}. "
               "Suggestions are only saved when you approve them.")
    if result.suggestions:
        with st.expander("Review automatically categorized transactions", expanded=True):
            preview = []
            for k, label in result.suggestions.items():
                row = result.bank[k]
                link = result.links.get(k)
                obs = result.combined(link[0]) if link else {}
                preview.append({"Provisional category": label, "Party": party_name(result, k),
                                "Amount": rupees(row["debit"] or row["credit"]),
                                **descriptions(result, link, obs), "Date": day(row["date"]),
                                "Direction": "Debit" if (row["debit"] or 0) else "Credit",
                                "Reason": result.reasons[k], "SBI ID": k,
                                "App": obs.get("provider"), "Tag": obs.get("provider_tag")})
            st.dataframe(preview, hide_index=True, alt="Suggested categories awaiting human review")
            st.caption("Open Review transaction groups below to approve or change the suggestions.")
    if not st.toggle("Review transaction groups"):
        return
    include = st.toggle("Include previously categorized transactions")
    current = None
    if include and result.categories:
        current = st.selectbox("Filter by current category", sorted(set(result.categories.values()), key=str.casefold),
                               index=None, placeholder="All groups - type to find a saved category",
                               key="category-filter-"+scope)
    choices = groups(result, include)
    if current:
        choices = {}
        for k, label in result.categories.items():
            if label == current:
                side = "Debit" if result.bank[k]["debit"] else "Credit"
                choices.setdefault((side, "Saved category", label), []).append(k)
        st.caption("Select the payments to change under Apply to these SBI rows. All other payments keep their category.")
    elif result.suggestions and not include and st.toggle("Group suggestions by category"):
        choices = {}
        for k, label in result.suggestions.items():
            side = "Debit" if (result.bank[k]["debit"] or 0) else "Credit"
            choices.setdefault((side, "Suggested category", label), []).append(k)
    if not choices:
        st.success("Every transaction has a category.")
        return

    def describe(group):
        side, basis, name = group
        if basis == "Saved category":
            return f"{side} / {len(choices[group])} payments"
        if basis == "Transaction Details":
            name = paytm_details(result, result.links[choices[group][0]][0])[0]
        suggested = sum(k in result.suggestions for k in choices[group])
        return f"{name} / {side} / {len(choices[group])} payments / {basis} / {suggested} suggested"

    group = st.selectbox("Payment direction" if current else "Similar transactions", list(choices), format_func=describe)
    ids = choices[group]
    amounts = {k: result.bank[k]["debit"] or result.bank[k]["credit"] for k in ids}
    table = {k: review_row(result, k) for k in ids}
    dates = [r["Date"] for r in table.values()]
    st.text(f"{len(ids)} transactions / {rupees(sum(amounts.values()))} / {min(dates)} to {max(dates)}")
    st.caption("Scroll right for references, source files and matching details. Double-click a cell to read its full text.")
    review_table(list(table.values()), "Payments in the selected category review group", pin=True)
    token = sha256(repr((scope, group, ids, [result.categories.get(k) for k in ids])).encode()).hexdigest()
    defaults = [k for k in ids if k not in result.categories]
    selected = st.multiselect("Apply to these SBI rows", ids, default=defaults, key="pick-"+token,
                              format_func=lambda k: payment_label(table[k], k))
    st.caption(f"Selected {len(selected)} of {len(ids)} / {rupees(sum(amounts[k] for k in selected))}. "
               "Remove any exceptions before saving. Leave uncertain rows unassigned.")
    if len(ids) > 1 and st.toggle("Split by amount", key="split-"+token):
        review_split(archive, result, labels, token, selected, amounts, table)
        return
    proposals = {result.suggestions.get(k) for k in selected}
    accept = len(proposals) == 1 and None not in proposals
    if accept:
        suggested = result.suggestions[selected[0]]
        st.text(f"Suggested for all selected rows: {suggested}")
        if st.button("Approve suggested category", key="accept-"+token):
            try:
                assign(archive, result, selected, suggested)
            except ValueError as exc:
                st.error(str(exc))
                return
            st.session_state["category_notice"] = f"Approved {len(selected)} SBI rows. Rebuild the workbook to export changes."
            st.rerun()
    elif any(proposals):
        st.info("Select only rows with the same suggestion to approve it, or enter your own category below.")
    st.caption("Choose a suggestion or enter a new category, for example Metro | Travel.")
    category = category_input("Category", labels, "label-"+token, focus_token=token)
    main, sub = category_parts(category)
    if main:
        st.text(f"Main category: {main}" + (f"    Subcategory: {sub}" if sub else ""))
    can_save = bool(category and selected)
    save = st.button("Save category", key="save-category", disabled=not can_save)
    if can_save and focus_request == token:
        _focus_save_button()
    clear = include and st.button("Clear selected categories", disabled=not selected)
    if save or clear:
        try:
            assign(archive, result, selected, category if save else None)
        except ValueError as exc:
            st.error(str(exc))
            return
        st.session_state["category_notice"] = f"Updated {len(selected)} SBI rows. Rebuild the workbook to export changes."
        st.rerun()
