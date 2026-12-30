"""Review groups in the current comparison, including unmatched SBI movements."""
from hashlib import sha256

import streamlit as st

from .categories import assign, category_parts, groups
from .enrichment import day, money, rupees


def review_categories(archive, result, labels, scope):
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
                preview.append({"Provisional category": label, "Reason": result.reasons[k],
                                "Date": day(row["date"]), "SBI ID": k,
                                "Direction": "Debit" if money(row["debit"]) else "Credit",
                                "Amount": rupees(money(row["debit"]) or money(row["credit"])),
                                "SBI details": row["details"], "App": obs.get("provider"),
                                "Description": obs.get("narration"), "Tag": obs.get("provider_tag")})
            st.dataframe(preview, hide_index=True, alt="Suggested categories awaiting human review")
            st.caption("Open Review transaction groups below to approve or change the suggestions.")
    if not st.toggle("Review transaction groups"):
        return
    include = st.toggle("Include previously categorized transactions")
    choices = groups(result, include)
    if result.suggestions and not include and st.toggle("Group suggestions by category"):
        choices = {}
        for k, label in result.suggestions.items():
            side = "Debit" if money(result.bank[k]["debit"]) else "Credit"
            choices.setdefault((side, "Suggested category", label), []).append(k)
    if not choices:
        st.success("Every transaction has a category.")
        return

    def describe(group):
        side, basis, name = group
        suggested = sum(k in result.suggestions for k in choices[group])
        return f"{name} / {side} / {len(choices[group])} payments / {basis} / {suggested} suggested"

    group = st.selectbox("Similar transactions", list(choices), format_func=describe)
    ids = choices[group]
    summary, amounts = [], {}
    for k in ids:
        row = result.bank[k]
        amounts[k] = money(row["debit"]) or money(row["credit"])
        link = result.links.get(k)
        obs = result.combined(link[0]) if link else {}
        summary.append({"SBI ID": k, "Date": day(row["date"]), "Amount": rupees(amounts[k]),
                        "Suggestion": result.suggestions.get(k), "Reason": result.reasons.get(k),
                        "Provider tag": obs.get("provider_tag"), "Your category": result.categories.get(k), "SBI details": row["details"],
                        "Match": result.status(k), "Merchant": obs.get("merchant"),
                        "Counterparty": obs.get("counterparty"), "VPA": obs.get("vpa"),
                        "Description": obs.get("narration"), "Notes": obs.get("notes"),
                        "App": obs.get("provider")})
    dates = [r["Date"] for r in summary]
    st.text(f"{len(ids)} transactions / {rupees(sum(amounts.values()))} / {min(dates)} to {max(dates)}")
    st.dataframe(summary, hide_index=True, alt="SBI movements and linked details for this group")
    token = sha256(repr((scope, group, ids, [result.categories.get(k) for k in ids])).encode()).hexdigest()
    defaults = [k for k in ids if k not in result.categories]
    selected = st.multiselect("Apply to these SBI rows", ids, default=defaults, key="pick-"+token,
                              format_func=lambda k: f"{k} / {day(result.bank[k]['date'])} / {rupees(amounts[k])}")
    st.caption(f"Selected {len(selected)} of {len(ids)} / {rupees(sum(amounts[k] for k in selected))}. "
               "Remove any exceptions before saving. Leave uncertain rows unassigned.")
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
