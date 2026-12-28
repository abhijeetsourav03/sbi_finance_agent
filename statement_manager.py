"""Run with python -m streamlit run statement_manager.py --server.address 127.0.0.1"""
import json
import os
from pathlib import Path
import sqlite3

import streamlit as st

from src.statement_manager.normalize import ALIASES, suggest
from src.statement_manager.storage import Archive, PROVIDERS, ROOT, coverage


def show_rows(rows: list[dict], key: str) -> None:
    query = st.text_input("Search records", key=f"find-{key}").casefold().strip()
    if query:
        rows = [r for r in rows if any(query in str(v).casefold() for v in r.values() if v is not None)]
    pages = max(1, (len(rows) + 49) // 50)
    page = st.number_input("Page", 1, pages, key=f"page-{key}-{pages}") if pages > 1 else 1
    st.caption(f"{len(rows):,} records · page {page} of {pages} · amounts in paise")
    st.dataframe(rows[(page - 1) * 50:page * 50], hide_index=True,
                 alt="Normalized records with exact paise, dates, source fields and provenance")


def upload(archive: Archive, provider: str, profile: str) -> None:
    with st.form(f"upload-{provider}:{profile}", clear_on_submit=True):
        files = st.file_uploader("Choose statements from your computer", type=["csv", "xlsx", "pdf"],
                                 accept_multiple_files=True, max_upload_size=20,
                                 help="UTF-8 CSV, unlocked Excel or text PDF with a table. Up to 20 MB each.")
        submitted = st.form_submit_button("Save files for review", type="primary", icon=":material/upload:")
    if not submitted:
        return
    if not files:
        st.warning("Choose at least one file.")
    added = []
    for file in files:
        st.text(file.name)
        try:
            digest, new = archive.receive(provider, profile, file.name, file.getvalue())
            if not new:
                original = archive.item(digest)
                st.warning("Duplicate file. No additional records created.")
                st.text(f"Original: {original['provider']} / {original['profile']} / {original['filename']}")
                continue
            added.append(digest)
            archive.inspect(digest)
            st.success("Original saved. Confirm the mapping below.")
        except ValueError as exc:
            st.error(str(exc))
        except (sqlite3.Error, OSError):
            st.error("Could not read or store this file. Check path length, disk space and access.")
    if added:
        st.session_state["selected"] = added[0]
        st.session_state.pop("history_search", None)


def map_columns(headers: list[str], key: str) -> tuple[dict, str, str]:
    defaults = suggest(headers)
    mode = st.segmented_control("Amount layout", ["Amount and direction", "Debit and credit"],
                                default="Debit and credit" if {"debit", "credit"} & defaults.keys()
                                else "Amount and direction", required=True, key=key + "layout")
    fields = ["date", "debit", "credit"] if mode == "Debit and credit" else ["date", "amount", "direction"]
    mapping = {}

    def choose(field: str) -> None:
        options = list(range(len(headers)))
        index = st.selectbox(field.replace("_", " ").capitalize(), options,
                             format_func=lambda i: f"{i + 1} · {headers[i] or '(blank)'}",
                             index=defaults.get(field), key=key + field, placeholder="Unmapped")
        if index is not None:
            mapping[field] = index

    for col, field in zip(st.columns(3), fields):
        with col:
            choose(field)
    left, right = st.columns(2)
    money_headers = [headers[mapping[k]].casefold() for k in ("amount", "debit", "credit") if k in mapping]
    unit_default = "paise" if any("paise" in h for h in money_headers) else "INR"
    unit = left.segmented_control("Source unit", ["INR", "paise"], default=unit_default,
                                  key=key + "unit" + unit_default, required=True)
    order = right.segmented_control("Non-ISO date order", ["DMY", "MDY"], default="DMY",
                                    required=True, key=key + "order")
    with st.expander("Optional fields · check references, time and counterparty"):
        cols = st.columns(3)
        for i, field in enumerate(k for k in ALIASES if k not in ("date", "debit", "credit", "amount", "direction")):
            with cols[i % 3]:
                choose(field)
    return mapping, unit, order


def review(archive: Archive, item: dict) -> None:
    digest = item["digest"]
    st.text(f"{item['filename']}  ·  {item['provider']}  /  {item['profile']}")
    st.caption(f"SHA-256 · {digest}")
    if item["state"] == "Imported":
        st.success(f"Imported {item['n']} observations · {item['first_day']} to {item['last_day']}")
        with st.expander("Schema and mappings"):
            st.json(json.loads(item["schema_info"]))
            st.json(json.loads(item["config"]))
        show_rows(archive.records(digest), digest)
        return
    if item["state"] == "Validation failed":
        with st.expander("Last saved validation report"):
            st.json(json.loads(item["errors"]))
            st.json(json.loads(item["config"]))
    if item["state"] == "Read error":
        st.error(item["errors"])
        if not st.button("Retry file"):
            return
    if st.session_state.get("active_digest") != digest:
        st.session_state.tables = archive.inspect(digest)
        st.session_state.active_digest = digest
    tables = st.session_state.tables
    sheet = st.selectbox("Worksheet or table", list(tables), key=digest + "sheet")
    st.text(sheet)
    if len(tables) > 1:
        st.warning("Only the chosen sheet will be imported. Export separate files for additional transaction sheets.")
    table = tables[sheet]
    if not table:
        st.warning("This sheet is empty. Select a transaction sheet.")
        return
    st.caption("Original rows · preview of the first eight logical records")
    st.dataframe([{str(i + 1): v for i, v in enumerate(row)} for row in table[:8]],
                 hide_index=True, alt="Original rows for identifying headers and data columns")
    prefix = digest + ":" + sheet + ":"
    header = st.number_input("Header row", 1, len(table), key=prefix + "header") - 1
    if header:
        st.warning(f"The first {header} rows will be preserved as source data only. Check for transactions above the header.")
    headers = table[header]
    if not any(headers):
        st.warning("Select a row containing column names.")
        return
    st.text("Detected columns · " + " | ".join(headers))
    mapping, unit, order = map_columns(headers, prefix + str(header))
    config = dict(sheet=sheet, header=header, mapping=mapping, unit=unit, order=order)
    records, errors = archive.preview(digest, tables, config)
    if records:
        days = [r.transaction_date for r in records]
        st.subheader("Normalized preview")
        st.caption(f"{len(records)} valid · {min(days)} to {max(days)} · {len(errors)} invalid")
        show_rows([r.model_dump(mode="json") for r in records], prefix)
    if errors:
        st.error("Import blocked. Fix the mapping or upload a corrected file. No rows were imported.")
        st.dataframe([{"Row": n, "Issue": e} for n, e in errors.items()],
                     hide_index=True, alt="Validation errors by original record number")
        if st.button("Save validation report"):
            archive.save(digest, config)
            st.rerun()
        return
    st.caption("Confirm the sheet, amount unit and date order. Each file is imported once.")
    if st.button(f"Import {len(records)} records", type="primary", key="save-" + digest):
        archive.save(digest, config)
        st.session_state.pop("tables", None)
        st.session_state.pop("active_digest", None)
        st.rerun()


st.set_page_config(page_title="Statement Manager · Finance", layout="wide")
st.title("Statement Manager")
st.caption("Local archive  /  Import history  /  Source observations before reconciliation")
try:
    archive = Archive(Path(os.environ.get("STATEMENT_ROOT", ROOT)), os.environ.get("STATEMENT_OWNER", "local"))
    history = archive.history()
    with st.sidebar:
        st.subheader("Import destination")
        provider = st.selectbox("Provider", list(PROVIDERS), key="provider")
        profiles = sorted({i["profile"] for i in history if i["provider"] == provider} | {"Primary"})
        profile = st.selectbox("Payment profile or account", profiles + [None],
                               index=profiles.index("Primary"), key="profile-" + provider,
                               format_func=lambda p: p if p is not None else "+ New profile")
        if profile is None:
            profile = st.text_input("New profile alias", key="alias-" + provider,
                                    max_chars=80, placeholder="Old number or second account").strip()
            if not profile:
                st.info("Enter an alias. Avoid full phone or account numbers.")
                st.stop()
        st.caption("Keep separate accounts under different aliases. Changing this destination resets the upload form.")
        st.text("Archive folder / " + PROVIDERS[provider])
        st.divider()
        st.download_button("Download synthetic CSV", data=(
            "date,amount_inr,direction,counterparty,status\n"
            "2025-04-01,10.09,debit,Example Store,completed\n"
            "2025-04-10,3.00,credit,,pending\n"
        ), file_name="synthetic-example.csv", mime="text/csv", on_click="ignore")
        st.caption("For practice, use a separate test workspace. Import once, then try the same file again.")
    with st.container(border=True):
        st.subheader("Add statements")
        st.text(f"{provider}  /  {profile}")
        upload(archive, provider, profile)
    history = archive.history()
    left, middle, right = st.columns(3)
    left.metric("Archived files", len(history))
    middle.metric("Imported observations", sum(i["n"] for i in history))
    right.metric("Needs attention", sum(i["state"] != "Imported" for i in history))
    if not history:
        st.info("Choose a provider and profile, then save one or more statements to preview their columns.")
        st.stop()
    st.subheader("Import history")
    search = st.text_input("Filter by filename, provider or profile", key="history_search").strip().casefold()
    visible = {i["digest"]: i for i in history if search in
               " ".join((i["filename"], i["provider"], i["profile"])).casefold()}
    if not visible:
        st.info("No matching files.")
        st.stop()
    fields = ("filename", "provider", "profile", "state", "n", "first_day", "last_day", "created")
    st.dataframe([{k if k != "n" else "records": i[k] for k in fields} for i in visible.values()],
                 hide_index=True, alt="Local import status, record counts, observed date ranges and UTC upload times")
    with st.expander("Coverage and overlaps · all profiles"):
        st.caption("Observed date spans only. Gaps may indicate inactivity. Overlaps do not prove duplicates.")
        spans = coverage(history)
        if spans:
            st.dataframe(spans, hide_index=True, alt="Overlaps and possible gaps within each provider and profile")
        else:
            st.caption("Import a validated file to see coverage.")
    st.subheader("Inspect a file")
    selected = st.selectbox("Archived statement", list(visible), key="selected",
                            format_func=lambda d: f"{visible[d]['filename']} · {visible[d]['profile']} · {d[:10]}")
    review(archive, visible[selected])
except ValueError as exc:
    st.error(str(exc))
except (OSError, sqlite3.Error):
    st.error("Local archive unavailable. Check directory access and available disk space.")
