"""Review groups in the current comparison, including unmatched SBI movements."""
from hashlib import sha256

import streamlit as st

from .categories import assign, groups
from .enrichment import day, money, rupees


def review_categories(archive, result, labels, scope):
    st.subheader("Categorize similar transactions")
    st.caption(f"{len(result.categories):,} of {len(result.bank):,} SBI rows categorized. "
               "Only selected rows change. Future payments stay unassigned.")
    notice = st.session_state.pop("category_notice", None)
    if notice:
        st.success(notice)
    if not st.toggle("Review transaction groups"):
        return
    include = st.toggle("Include previously categorized transactions")
    choices = groups(result, include)
    if not choices:
        st.success("Every transaction has a category.")
        return

    def describe(group):
        side, basis, name = group
        return f"{name} / {side} / {len(choices[group])} payments / {basis}"

    group = st.selectbox("Similar transactions", list(choices), format_func=describe)
    ids = choices[group]
    summary, amounts = [], {}
    for k in ids:
        row = result.bank[k]
        amounts[k] = money(row["debit"]) or money(row["credit"])
        link = result.links.get(k)
        obs = result.combined(link[0]) if link else {}
        summary.append({"SBI ID": k, "Date": day(row["date"]), "Amount": rupees(amounts[k]),
                        "Category": result.categories.get(k), "SBI details": row["details"],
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
    previous = st.selectbox("Reuse a saved category", labels, index=None,
                            key="existing-"+token) if labels else None
    category = previous or st.text_input("What category do these transactions belong to?",
                                        max_chars=100, placeholder="Enter a category", key="label-"+token).strip()
    save = st.button("Save category", disabled=not (category and selected))
    clear = include and st.button("Clear selected categories", disabled=not selected)
    if save or clear:
        try:
            assign(archive, result, selected, category if save else None)
        except ValueError as exc:
            st.error(str(exc))
            return
        st.session_state["category_notice"] = f"Updated {len(selected)} SBI rows. Rebuild the workbook to export changes."
        st.rerun()
