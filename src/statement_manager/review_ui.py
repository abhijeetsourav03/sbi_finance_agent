"""Local enrichment workspace. Manual decisions are scoped to the selected inputs."""
from hashlib import sha256
import json
from zipfile import BadZipFile

import streamlit as st

from .categories import load_categories
from .category_ui import review_categories
from .enrichment import master, reconcile, rupees, money
from .inbox import candidates
from .pdf_layout import LayoutRequired
from .processed import collect
from .ledger_ui import render_ledger
from .report import workbook
from .storage import PROVIDERS, identity


def sources(archive, history):
    files = {}
    for r in history:
        if r["state"] != "Imported":
            continue
        doc_type = json.loads(r.get("config") or "{}").get("document_type")
        if doc_type=="upi_statement" or (not doc_type and PROVIDERS[r["provider"]].startswith("upi/")):
            label = f'{r["provider"]} / {r["profile"]} / {r["filename"]} / {r["digest"][:12]}'
            files[label] = r["digest"]
    for provider in PROVIDERS:
        for path in candidates(archive, provider):
            files[f"Folder / {provider} / {path}"] = (provider, path)
    return files


def comparison_row(observation, **extra):
    source = dict(observation)
    return {"UPI description": source.pop("narration", None),
            **extra, **source}


def render(archive, history, show_rows):
    st.header("SBI enrichment")
    st.caption("One row per SBI movement. Match by date, amount and UPI details. "
               "CSV and Excel records are reused from SQLite. PDF and HTML extracts stay with the provider. Use imported copies for named profiles.")
    files = sources(archive, history)
    path = archive.root.parent / "processed" / "sbi_master_transactions.xlsx"
    local = archive.owner == identity("local") and path.is_file() and path.resolve() == path
    upload = st.file_uploader("SBI master workbook" + (" (optional override)" if local else ""), type=["xlsx"])
    if not upload and local:
        st.text(str(path))
    names = st.multiselect("UPI exports for this SBI account", list(files))
    account = st.text_input("SBI account last four digits (optional)", max_chars=4)
    if account and (not account.isascii() or not account.isdigit() or len(account) != 4):
        st.warning("Enter exactly four digits.")
        return
    st.caption("Leave exports empty to categorize the SBI master alone.")
    allowed = st.checkbox("I checked the selected sources for this SBI account and understand that only SBI movements enter the ledger.")
    selection = ("processed-v2", archive.owner, upload.file_id if upload else None, names, allowed, account)
    state = st.session_state
    if state.get("selection") != selection:
        state.pop("run_data", None)
        state.pop("layout_prompt", None)
        state["selection"] = selection
    compare = st.button("Compare transactions", type="primary", disabled=not (allowed and (local or upload)))
    ask_pdf = False
    if "layout_prompt" in state and not compare:
        st.text(state.layout_prompt)
        st.info("Local Qwen can map unfamiliar PDFs in this comparison using masked field types. "
                "Names, amounts and references stay out of the prompt. "
                "Use Statement Manager to approve a layout for reuse.")
        ask_pdf = st.button("Use local Qwen and compare", type="primary")
    if compare or ask_pdf:
        state.pop("layout_prompt", None)
        state.pop("run_data", None)
        try:
            data = upload.getvalue() if upload else path.read_bytes()
            bank = master(data)
            activity = []
            records = collect(archive, {name: files[name] for name in names}, bank=bank, ask_pdf=ask_pdf, activity=activity)
            scope = sha256(data)
            digests = {o["sha256"] for o in records}
            scope.update(repr((account, sorted(names), sorted(digests))).encode())
            # Revised extraction rules can change the meaning of a source row.
            for item in history:
                if item["digest"] in digests and "schema_version" in (item["config"] or ""):
                    scope.update(item["config"].encode())
            state.run_data = bank, records, scope.hexdigest(), activity
            if ask_pdf:
                st.rerun()
        except LayoutRequired as exc:
            state.layout_prompt = str(exc)
            st.rerun()
        except (OSError, ValueError, BadZipFile) as exc:
            st.error(str(exc))
    if "run_data" not in state:
        return
    bank, records, scope, activity = state.run_data
    with st.expander("Processed statements"):
        st.dataframe(activity, hide_index=True, alt="Source files, reuse status and verified workbook paths")
    if bank.corrected_cells:
        st.info(f"Resolved Excel precision artifacts in {len(bank.corrected_cells):,} SBI cells. "
                "See the Validation Report for row numbers and fields.")
    decisions = archive.decisions(scope)
    try:
        result = reconcile(bank, records, decisions, account)
    except ValueError:
        if not decisions:
            raise
        # Older comparisons may include manual links that are no longer eligible.
        result = reconcile(bank, records, account=account)
        stale = [k for k, i in decisions.items() if i not in result.choices.get(k, {})]
        if not stale:
            raise
        result = reconcile(bank, records, {k: i for k, i in decisions.items() if k not in stale}, account)
        st.warning("These previous confirmations no longer pass matching checks and are excluded from "
                   "this comparison. Your saved categories are unchanged.")
        for k in stale:
            st.text(f"SBI ID {k} / {bank[k]['details']}")
            if st.button("Remove this confirmation", key=f"remove-{scope}-{k}"):
                archive.decide(scope, decisions, k, None)
                st.rerun()
    labels = load_categories(archive, result)
    for col, label in zip(st.columns(6), ["SBI rows", "Exact", "Confirmed", "Probable", "Ambiguous", "Unmatched"]):
        col.metric(label, len(bank) if label == "SBI rows" else result.counts[label])
    st.caption(f"{len(result.links):,} of {len(bank):,} SBI transactions enriched. "
               "Exact links use date, amount and direction. References and payment details only break ties. Extra UPI records are ignored. "
               "Unmatched SBI rows remain in the ledger.")

    def description(k):
        row = bank[k]
        return f'{result.status(k)} / {row["date"]} / {rupees(money(row["debit"]) or money(row["credit"]))} / {row["details"]} / {k}'

    pending = [k for k, ids in result.choices.items() if ids]
    if pending:
        k = st.selectbox("Review possible matches", pending, format_func=description)
        st.text(str(bank[k]["reference"]))
        options = dict(sorted(result.choices[k].items(), key=lambda entry: (
            "UPI reference" in entry[1], entry[1].count(",")), reverse=True))
        show_rows([comparison_row(o, Evidence=v) for i, v in options.items() for o in result.sources[i]], "choices")
        def option(i):
            o = result.combined(i)
            return f'{o["provider"]} / {o["profile"]} / {o["filename"]} / row {o["row_number"]} / {i[:10]}'
        selected = st.selectbox("Verified observation", list(options), index=None, format_func=option, key="choice-"+k)
        if st.button("Confirm match", disabled=selected is None):
            archive.decide(scope, decisions, k, selected)
            st.rerun()
    if decisions and st.button("Undo last confirmation"):
        archive.decide(scope, decisions, next(reversed(decisions)), None)
        st.rerun()
    multiple = [(k, i) for k, (i, _, _) in result.links.items() if len(result.sources[i]) > 1]
    if multiple:
        with st.expander(f"Inspect combined sources for {len(multiple)} SBI movements"):
            st.caption("Each source is shown separately. Differences are flagged in the ledger. "
                       "Only the SBI amount counts.")
            show_rows([comparison_row(o, SBI_ID=k, Differences=", ".join(result.differences(i)))
                       for k, i in multiple for o in result.sources[i]], "combined")
    review_categories(archive, result, labels, scope, records, account)
    with st.expander("Inspect SBI ledger and linked evidence"):
        render_ledger(result, scope)
    st.info("Confirmations are saved locally for this owner, workbook, account filter and source selection.")
    save = archive.owner == identity("local") and st.checkbox(
        "Also save a separate copy in data/processed (never overwrite)")
    if st.button("Validate and build workbook"):
        try:
            data = workbook(result)
            st.download_button("Download enriched workbook", data, "sbi_enriched_transactions.xlsx", on_click="ignore")
        except ValueError as exc:
            st.error(str(exc))
            return
        if save:
            destination = path.with_name("sbi_enriched_transactions.xlsx")
            if destination.parent.resolve() != destination.parent:
                st.error("Check the processed directory path.")
                return
            destination.parent.mkdir(exist_ok=True)
            try:
                with destination.open("xb") as out:
                    out.write(data)
                st.success(f"Saved {destination}")
            except FileExistsError:
                st.warning("A report already exists. Download this version using a new name.")
