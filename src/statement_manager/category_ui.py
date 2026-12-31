"""Review groups in the current comparison, including unmatched SBI movements."""
from hashlib import sha256

import streamlit as st

from . import sbi_details
from .categories import assign, assign_split, category_parts, groups, paytm_details, split_amounts
from .context import bank_values, context_for, folder_cells, review_sources, refund_clues, refund_comparison
from .enrichment import day, rupees
from .report import enriched_row


def descriptions(result, link, obs):
    details = paytm_details(result, link[0]) if link else []
    return {"Transaction Details": " | ".join(details) or obs.get("narration") or "",
            "UPI reference": obs.get("upi_reference") or "", "UPI notes": obs.get("notes") or ""}


def payment_label(row):
    text = " ".join((row["Transaction Details"] or "No UPI details").split())
    if row["UPI evidence"].startswith("Unconfirmed"):
        text = "Unconfirmed / " + text
    if row.get("Review clue"):
        text = "Possible refund / " + text
    if len(text) > 65:
        text = text[:62] + "..."
    return f'{row["Date"]} / {row["Amount"]} / {text} / SBI ID {row["SBI ID"]}'


def show_evidence(archive, result, records, account, rows, token, clues):
    key = next((k for k in rows if k in clues), next(iter(rows)))
    if len(rows) > 1:
        key = st.selectbox("Inspect transaction evidence", list(rows), index=list(rows).index(key), key="description-"+token,
                           format_func=lambda k: payment_label(rows[k]),
                           help="Inspecting one payment leaves the category selection unchanged.")
    record = rows[key]
    st.text(f"{record['Match']} - {record['Match reason']}", width="stretch")
    if candidates := clues.get(key):
        st.info("Possible refund or reversal. An earlier SBI debit has the same date and amount. "
                + " ".join(dict.fromkeys(candidates.values())))
        if len(candidates) > 1:
            st.caption("Several debits qualify. No original payment has been selected.")
        st.dataframe(refund_comparison(result, key, candidates), hide_index=True,
                     alt="Selected SBI credit and possible original debits")
        st.caption("Compare these rows before categorizing. The debit is shown for context only. "
                   "No refund has been confirmed or deducted from spending.")
    if record["UPI evidence"].startswith("Unconfirmed"):
        st.warning(f"{record['UPI evidence']}. Date, amount and direction agree. "
                   "Check the references and source records below before categorizing. "
                   "These details are excluded from the ledger.")
    for field in ("Transaction Details", "UPI reference", "UPI notes"):
        if record[field]:
            st.caption(field)
            st.text(record[field], width="stretch")
    with st.expander("Transaction evidence", expanded=key not in result.links):
        bank = result.bank[key]
        st.text(f"SBI ID {key} / {result.status(key)}")
        if checks := result.match_checks.get(key):
            st.caption("Matching checks in order. Each count includes only payments that passed earlier checks. "
                       "Repeated observations of the same payment count once.")
            st.dataframe([{"Criterion": name, "SBI / scope": value, "Result": outcome}
                          for name, value, outcome in checks], hide_index=True, alt="SBI to UPI matching checks")
        st.text(bank["details"], width="stretch")
        parsed = sbi_details.parse(bank["details"])
        fields = [{"SBI field": sbi_details.COLUMNS[k][0], "Value": v} for k, v in parsed.items() if v]
        if fields:
            st.dataframe(fields, hide_index=True, alt="Fields read from the SBI narration")
        st.json(bank_values(bank), expanded=False)
        other, payments = context_for(result, key, records, account)
        st.caption("Other rows may share a reference or the same date and amount. "
                   "Context alone does not establish a match or category.")
        if payments:
            st.dataframe(payments, hide_index=True, alt="Linked, candidate and contextual UPI records")
            def label(i):
                r = payments[i]
                return f"{r['Relation']} / {r['provider']} / {r['Direction']} / {r['Amount']} / {r['Transaction Details'] or r['row_number']}"
            choice = st.selectbox("Inspect UPI source record", range(len(payments)), format_func=label,
                                  key=f"source-{token}-{key}")
            payment = payments[choice]
            st.text(f"{payment['Relation']} / {payment['provider']} / {payment['transaction_date']} / "
                    f"{payment['Direction']} / {payment['Amount']}")
            for field in ("Transaction Details", "UPI reference", "UPI notes", "Checks"):
                st.text(f"{field}: {payment[field] or 'Unavailable'}", width="stretch")
            st.json(payment, expanded=False)
            cells = archive.source_cells(payment["observation_id"])
            if cells is None and st.button("Read original folder row", key="raw-"+payment["observation_id"]):
                try:
                    cells = folder_cells(archive, payment)
                except (OSError, ValueError):
                    st.warning("Could not verify the source row. Check the original file and row number shown above.")
            if cells is not None:
                st.caption("Original cells in source order")
                st.json(cells, expanded=False)
        else:
            st.caption("No related UPI records in the current selection.")
        if other:
            st.dataframe(other, hide_index=True, alt="Other SBI rows sharing a reference or date and amount")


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
            st.dataframe([rows[k] for k in keys], hide_index=True, alt=heading)
            prefix = "Lower" if not side else "Higher"
            widget = f"{side}-{token}"
            existing = st.selectbox(f"{prefix} group saved category", labels, index=None,
                                    key="saved-"+widget) if labels else None
            category = existing or st.text_input(f"{prefix} group category", max_chars=100,
                                                  key="new-"+widget).strip()
            categories.append(category)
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


def review_categories(archive, result, labels, scope, records, account):
    st.subheader("Categorize similar transactions")
    st.caption(f"{len(result.categories):,} of {len(result.bank):,} SBI rows categorized. "
               "Only selected rows change. Future payments stay unassigned.")
    notice = st.session_state.pop("category_notice", None)
    if notice:
        st.success(notice)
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
                preview.append({"Provisional category": label,
                                "Amount": rupees(row["debit"] or row["credit"]),
                                **descriptions(result, link, obs), "Date": day(row["date"]),
                                "Direction": "Debit" if (row["debit"] or 0) else "Credit",
                                "Reason": result.reasons[k], "SBI ID": k,
                                "App": obs.get("provider"), "Tag": obs.get("provider_tag")})
            st.dataframe(preview, hide_index=True, alt="Suggested categories awaiting human review")
            st.caption("Open Review transaction groups below to approve or change the suggestions.")
    if not st.toggle("Review transaction groups"):
        return
    st.caption("The table follows Enriched Transactions in workbook order. Scroll horizontally or expand "
               "the table to see every SBI and UPI field. Amounts are in rupees.")
    include = st.toggle("Include previously categorized transactions")
    choices = groups(result, include)
    if result.suggestions and not include and st.toggle("Group suggestions by category"):
        choices = {}
        for k, label in result.suggestions.items():
            side = "Debit" if (result.bank[k]["debit"] or 0) else "Credit"
            choices.setdefault((side, "Suggested category", label), []).append(k)
    if not choices:
        st.success("Every transaction has a category.")
        return

    clues = refund_clues(result.bank)

    def describe(group):
        side, basis, name = group
        if basis == "Transaction Details":
            name = paytm_details(result, result.links[choices[group][0]][0])[0]
        suggested = sum(k in result.suggestions for k in choices[group])
        flag = "Possible refund / " if any(k in clues for k in choices[group]) else ""
        return f"{flag}{name} / {side} / {len(choices[group])} payments / {basis} / {suggested} suggested"

    group = st.selectbox("Similar transactions", list(choices), format_func=describe)
    ids = choices[group]
    context = review_sources(result, ids, records, account)
    summary, amounts = [], {}
    for k in ids:
        row = result.bank[k]
        amounts[k] = row["debit"] or row["credit"]
        link = result.links.get(k)
        obs = result.combined(link[0]) if link else {}
        options = context.get(k, [])
        evidence = result.status(k) if link else "No linked UPI record"
        display_source = obs
        if len(options) == 1:
            display_source = options[0]
            evidence = f"Unconfirmed / {display_source['provider']}"
        elif options:
            evidence = f"Unconfirmed / {len(options)} records to inspect"
        summary.append({"Date": day(row["date"]), "Amount": rupees(amounts[k]), "SBI ID": k,
                        "Review clue": k in clues, "Match": result.status(k), "Match reason": result.match_reasons[k],
                        "UPI evidence": evidence, **descriptions(result, link, display_source)})
    dates = [r["Date"] for r in summary]
    st.text(f"{len(ids)} transactions / {rupees(sum(amounts.values()))} / {min(dates)} to {max(dates)}")
    if context:
        st.caption("Unconfirmed UPI details are for review only. Multiple possibilities are shown separately in Transaction evidence.")
    table = {k: bank_values(enriched_row(result, k)) for k in ids}
    if any(k in clues for k in ids):
        table = {k: {"Review clue": "Possible refund" if k in clues else None, **row} for k, row in table.items()}
        st.caption("Review clue is shown here only. Select a flagged credit below to compare the SBI movements.")
    st.dataframe(list(table.values()), hide_index=True, column_config={
        "details": st.column_config.TextColumn(width="large"),
        "UPI description": st.column_config.TextColumn(width="large"),
        "Evidence": st.column_config.TextColumn(width="large"),
    }, alt="Enriched Transactions for the selected group")
    token = sha256(repr((scope, group, ids, [result.categories.get(k) for k in ids])).encode()).hexdigest()
    by_id = {r["SBI ID"]: r for r in summary}
    show_evidence(archive, result, records, account, by_id, token, clues)
    defaults = [k for k in ids if k not in result.categories]
    selected = st.multiselect("Apply to these SBI rows", ids, default=defaults, key="pick-"+token,
                              format_func=lambda k: payment_label(by_id[k]))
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
    previous = st.selectbox("Reuse a saved category", labels, index=None,
                            key="existing-"+token) if labels else None
    st.caption("Enter a single category or use Subcategory | Main category, for example Metro | Travel.")
    category = previous or st.text_input("What category do these transactions belong to?",
                                        max_chars=100, placeholder="Metro | Travel", key="label-"+token).strip()
    main, sub = category_parts(category)
    invalid = bool(category and "|" in category and not sub)
    if invalid:
        st.warning("Use one separator and enter both names, for example Metro | Travel.")
    elif main:
        st.text(f"Main category: {main}" + (f"    Subcategory: {sub}" if sub else ""))
    save = st.button("Save category", disabled=invalid or not (category and selected))
    clear = include and st.button("Clear selected categories", disabled=not selected)
    if save or clear:
        try:
            assign(archive, result, selected, category if save else None)
        except ValueError as exc:
            st.error(str(exc))
            return
        st.session_state["category_notice"] = f"Updated {len(selected)} SBI rows. Rebuild the workbook to export changes."
        st.rerun()
