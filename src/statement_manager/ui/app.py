"""Statement Manager navigation and import screens."""
import json
import os
from pathlib import Path
import sqlite3

import streamlit as st

from .. import schema
from ..enrichment import display
from .discovery_ui import adaptive, downloads, schema_view
from .review_ui import render
from ..inbox import candidates, receive_local
from ..pdf_layout import LayoutRequired, PaymentTables, payment_workbook
from ..providers import recognize, supplementary
from ..normalize import ALIASES
from ..schema import track_suggestions, defaults_for, detect_header, fingerprint, unresolved
from ..storage import Archive, PROVIDERS, ROOT, coverage


def show_rows(rows: list[dict], key: str) -> None:
    rows = [display(row) for row in rows]
    query = st.text_input("Search records", key=f"find-{key}").casefold().strip()
    if query:
        rows = [r for r in rows if any(query in str(v).casefold() for v in r.values() if v is not None)]
    pages = max(1, (len(rows) + 49) // 50)
    page = st.number_input("Page", 1, pages, key=f"page-{key}-{pages}") if pages > 1 else 1
    st.caption(f"{len(rows):,} records · page {page} of {pages} · amounts in rupees")
    st.dataframe(rows[(page - 1) * 50:page * 50], hide_index=True,
                 alt="Normalized records with rupee amounts, dates, source fields and provenance")


def upload(archive: Archive, provider: str, profile: str) -> None:
    with st.form(f"upload-{provider}:{profile}", clear_on_submit=True):
        types = ["csv", "xlsx", "pdf", "html", "json"]
        files = st.file_uploader("Choose statements from your computer", type=types,
                                 accept_multiple_files=True, max_upload_size=20,
                                 help="CSV, XLSX, text PDF, flat JSON or HTML tables. Up to 20 MB each.")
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
        except LayoutRequired:
            st.info("File archived. Preview the layout below.")
        except ValueError as exc:
            st.error(str(exc))
        except (sqlite3.Error, OSError):
            st.error("Could not read or store this file. Check path length, disk space and access.")
    if added:
        st.session_state["selected"] = added[0]
        st.session_state.pop("history_search", None)


def folder_inbox(archive: Archive, provider: str, profile: str) -> None:
    paths = candidates(archive, provider)
    if not paths:
        return
    st.subheader("Files in this provider folder")
    st.caption("Choose files for the selected profile only. Originals stay in place. "
               "Identical files are skipped even if renamed.")
    if provider == "Google Pay":
        st.info("Use My Activity HTML for Google Pay payments. Product, reward and other CSV exports "
                "are separate supporting information. JSON and account metadata are excluded.")
    groups = sorted({p.parts[0] if len(p.parts) > 1 else "." for p in paths})
    group = st.selectbox("Source subfolder", groups, key="folder-" + provider)
    paths = [p for p in paths if (p.parts[0] if len(p.parts) > 1 else ".") == group]
    with st.form(f"folder-{provider}:{profile}:{group}", clear_on_submit=True):
        selected = st.multiselect("Files to archive", [str(p) for p in paths])
        submitted = st.form_submit_button("Review folder files")
    if not submitted:
        return
    if not selected:
        st.warning("Choose at least one statement.")
        return
    opened = []
    for filename in selected:
        st.text(filename)
        try:
            digest, new = receive_local(archive, provider, profile, Path(filename))
            item = archive.item(digest)
            if not new:
                st.info("Already archived. No duplicate created.")
                st.text(f"Original destination: {item['provider']} / {item['profile']}")
            opened.append(digest)
            if new:
                archive.inspect(digest)
                st.success("Ready for preview.")
        except LayoutRequired:
            st.info("File archived. Preview the layout below.")
        except ValueError as exc:
            st.error(str(exc))
        except (OSError, sqlite3.Error):
            st.error("Cannot access the selected file or archive.")
    if opened:
        st.session_state["selected"] = opened[0]
        st.session_state.pop("history_search", None)


def local_help(headers: list[str], key: str, mapping: dict, rows) -> None:
    options = unresolved(headers, mapping)
    if not options:
        return
    with st.expander("Optional local AI help for unfamiliar labels"):
        st.caption("Select only column headings you recognize as safe. Check that the header row is correct. "
                   "Ollama receives the selected labels and positions plus the allowed field names. "
                   "Up to three masked examples illustrate the selected columns. Suggestions do not change your mappings.")
        selected = st.multiselect("Labels to share with local Ollama", list(options),
                                  format_func=lambda i: options[i], max_selections=16, key=key + "labels")
        cache = key + "advice"
        if st.button("Ask local Ollama once", disabled=not selected, key=key + "ask"):
            st.session_state.pop(cache, None)
            try:
                with st.spinner("Checking selected labels locally..."):
                    st.session_state[cache] = (selected, schema.propose(headers, mapping, selected, rows))
            except ValueError as exc:
                st.warning(str(exc))
        if cache in st.session_state and selected == st.session_state[cache][0]:
            advice = st.session_state[cache][1]
            if advice:
                st.caption("Review these suggestions and set the matching fields below.")
                st.table([{"Source column": headers[i], "Suggested field": field.replace("_", " ")}
                          for field, i in advice.items()], alt="Local suggestions for unmapped labels")
            else:
                st.info("No confident suggestion. Use the mapping controls below.")


def map_columns(headers: list[str], key: str, layout: dict) -> tuple[dict, str, str]:
    defaults = layout["mapping"]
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
    if all(mapping.get(k) == defaults.get(k) for k in ("amount", "debit", "credit")):
        unit_default = layout.get("unit", unit_default)
    unit = left.segmented_control("Source unit", ["INR", "paise"], default=unit_default,
                                  key=key + "unit" + unit_default, required=True)
    order = right.segmented_control("Non-ISO date order", ["DMY", "MDY"], default=layout.get("order", "DMY"),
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
        held = archive.held(digest)
        if held:
            st.warning(f"{len(held)} source events retained separately for review.")
            st.dataframe(held, hide_index=True, alt="Source events excluded from payment observations")
        downloads(archive,item)
        if st.toggle("Review or correct the imported configuration",key="correct-"+digest):
            adaptive(archive,item,archive.inspect(digest),show_rows,revision=True)
            return
        show_rows(archive.records(digest), digest)
        return
    if item["state"] == "Validation failed":
        with st.expander("Last saved validation report"):
            st.json(json.loads(item["errors"]))
            st.json(json.loads(item["config"]))
    needs_layout = item["state"] == "Needs layout approval"
    if needs_layout and st.session_state.get("active_digest") != digest:
        # Recheck older pending uploads against newly supported or approved layouts.
        try:
            st.session_state.tables = archive.inspect(digest)
            st.session_state.active_digest = digest
        except LayoutRequired:
            pass
    if item["state"] == "Read error" or (needs_layout and st.session_state.get("active_digest") != digest):
        if item["filename"].lower().endswith(".pdf"):
            st.info("For repeated payment blocks, local Qwen can suggest a layout from masked field types. "
                    "No names, amounts or references go to the model. Review before importing.")
            if st.button("Preview PDF with local Qwen", key="pdf-"+digest):
                with st.spinner("Checking PDF layout and payment totals"):
                    st.session_state.tables = archive.inspect(digest, ask_pdf=True)
                    st.session_state.active_digest = digest
                st.rerun()
        if needs_layout:
            return
        if item["errors"]:
            st.error(item["errors"])
        if not st.button("Retry file"):
            return
    if st.session_state.get("active_digest") != digest:
        st.session_state.tables = archive.inspect(digest)
        st.session_state.active_digest = digest
    tables = st.session_state.tables
    export = recognize(item["provider"], Path(item["filename"]).suffix.lower(), tables)
    if export:
        st.subheader("Provider preview")
        st.text(f"{item['provider']} / {export.sheet}")
        proposal = tables if isinstance(tables, PaymentTables) else None
        if proposal is not None:
            st.success("Sent and received totals agree with the PDF.")
            st.caption("Local Qwen proposed these positions. Import approves the layout for this profile."
                       if proposal.learned else "Recognised a built-in or approved layout. No model call.")
            with st.expander("PDF column positions and extracted table"):
                st.json({key: i+1 for key, i in proposal.mapping.items()})
                st.dataframe([dict(zip(tables[export.sheet][0], row)) for row in tables[export.sheet][1:]],
                             hide_index=True, alt="Extracted payments with original PDF page numbers")
        else:
            st.caption("Detected locally. No AI call. Payment status is reported by the source. "
                       "Counts include any failed and pending attempts. No bank reconciliation yet.")
        if len(tables) > 1:
            st.info("Only the matching transaction sheet is used. The original workbook retains all sheets.")
        config = export.config()
        records, errors = archive.preview(digest, tables, config)
        if export.metadata:
            st.caption(f"{export.metadata} metadata, blank or footer rows preserved separately.")
        if export.review:
            st.warning(f"{len(export.review)} events without a verified direction or payment amount. "
                       "They will be saved for review outside the payment observations.")
            st.dataframe([{"Row": n, "Reason": reason, "Source": " | ".join(tables[export.sheet][n-1])}
                          for n, reason in export.review.items()], hide_index=True,
                         alt="Source events held for review and their reasons")
        if errors:
            st.error("Import blocked. Review invalid source rows.")
            st.dataframe([{"Row": n, "Issue": msg} for n, msg in errors.items()],
                         hide_index=True, alt="Validation errors by original source row")
            return
        if not records:
            st.info("No directional payment observations. The original remains archived.")
            return
        days = [r.transaction_date for r in records]
        st.caption(f"{len(records)} observations from {min(days)} to {max(days)}")
        show_rows([r.model_dump(mode="json") for r in records], digest + ":provider")
        if proposal is not None:
            st.download_button("Download extracted payments", payment_workbook(proposal),
                               "extracted_payments.xlsx", on_click="ignore")
        if st.button(f"Import {len(records)} records", type="primary", key="save-" + digest):
            archive.save(digest, config, proposal=proposal)
            st.session_state.pop("tables", None)
            st.session_state.pop("active_digest", None)
            st.rerun()
        return
    if getattr(tables, "scanned", []):
        st.warning("Local OCR was used. Check every extracted value against the scan before importing.")
    if adaptive(archive,item,tables,show_rows):
        return
    sheet = st.selectbox("Worksheet or table", list(tables), key=digest + "sheet")
    st.text(sheet)
    if len(tables) > 1:
        st.warning("Only the chosen sheet will be imported. Export separate files for additional transaction sheets.")
    table = tables[sheet]
    if supplementary(item["provider"], table):
        st.info("Supplementary Google export. Direction and overlap with Google Pay activity "
                "are unverified. Kept outside payment observations.")
        st.text(" | ".join(table[0]))
        st.caption(f"{len(table)-1} supporting rows")
        if len(table) > 1:
            st.dataframe([dict(zip(table[0], row)) for row in table[1:]],
                         hide_index=True, alt="Supporting records from the Google export")
        return
    if not table:
        st.warning("This sheet is empty. Select a transaction sheet.")
        return
    st.caption("Original rows · preview of the first eight logical records")
    st.dataframe([{str(i + 1): v for i, v in enumerate(row)} for row in table[:8]],
                 hide_index=True, alt="Original rows for identifying headers and data columns")
    prefix = digest + ":" + sheet + ":"
    known = archive.layouts(item)
    guess = detect_header(table, known)
    header = st.number_input("Header row", 1, len(table), value=guess + 1, key=prefix + "header") - 1
    if header:
        st.warning(f"The first {header} rows will be preserved as source data only. Check for transactions above the header.")
    headers = table[header]
    if not any(headers):
        st.warning("Select a row containing column names.")
        return
    st.text("Detected columns · " + " | ".join(headers))
    key = prefix + str(header) + ":"
    layout = defaults_for(headers, known)
    if "version" in layout:
        st.success(f"Approved layout v{layout['version']} matched by column name. Confirm this file before import.")
    else:
        if known:
            st.warning("Layout changed. Review the new columns and mappings before import.")
        st.caption("Suggested from local header rules. Check all fields, including optional columns.")
        local_help(headers, key, layout["mapping"], table[header+1:header+21])
    mapping, unit, order = map_columns(headers, key, layout)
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
    remember = False
    if not fingerprint(headers):
        st.caption("This layout has blank or repeated labels. It can only be mapped for this file.")
    elif "version" not in layout or any(config[k] != layout[k] for k in ("mapping", "unit", "order")):
        remember = st.checkbox("Remember these mappings, units and date order for future matching statements",
                               key=key + "remember-" + json.dumps(config, sort_keys=True),
                               help="Applies to this provider, payment profile and file format. "
                                    "Saved only after successful import. Reordered columns are supported.")
    if st.button(f"Import {len(records)} records", type="primary", key="save-" + digest):
        archive.save(digest, config, remember=remember)
        st.session_state.pop("tables", None)
        st.session_state.pop("active_digest", None)
        st.rerun()


def main() -> None:
    st.set_page_config(page_title="Statement Manager · Finance", layout="wide")
    st.title("Statement Manager")
    st.caption("Local archive  /  Import history  /  Source observations before reconciliation")
    try:
        archive = Archive(Path(os.environ.get("STATEMENT_ROOT", ROOT)), os.environ.get("STATEMENT_OWNER", "local"))
        history = archive.history()
        workspace = st.sidebar.radio("Workspace", ["Statement Manager", "SBI enrichment", "Learned schemas"], key="workspace")
        if workspace=="Learned schemas":
            schema_view(archive)
            st.stop()
        if workspace=="SBI enrichment":
            render(archive, history, show_rows)
            st.stop()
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
            folder_inbox(archive, provider, profile)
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
        with track_suggestions(archive, selected):
            review(archive, visible[selected])
    except ValueError as exc:
        st.error(str(exc))
    except (OSError, sqlite3.Error):
        st.error("Local archive unavailable. Check directory access and available disk space.")
