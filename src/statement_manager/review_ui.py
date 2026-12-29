"""Local enrichment workspace. Manual decisions are scoped to the selected inputs."""
from hashlib import sha256
from zipfile import BadZipFile

import streamlit as st

from .enrichment import master, reconcile, rupees, money
from .formats import read_tables
from .inbox import candidates
from .pdf_layout import LayoutRequired, PaymentTables
from .providers import recognize
from .ledger_ui import render_ledger
from .report import workbook
from .storage import PROVIDERS, identity


def sources(archive, history):
    files = {}
    for r in history:
        if r["state"] == "Imported" and PROVIDERS[r["provider"]].startswith("upi/"):
            label = f'{r["provider"]} / {r["profile"]} / {r["filename"]} / {r["digest"][:12]}'
            files[label] = r["digest"]
    for provider in PROVIDERS:
        for path in candidates(archive, provider):
            files[f"Folder / {provider} / {path}"] = (provider, path)
    return files


def collect(archive, selected, *, ask_pdf=False):
    records, seen, plans = [], set(), {}
    for label, origin in selected.items():
        if isinstance(origin, str):
            digest = origin
            rows = archive.records(origin)
        else:
            provider, relative = origin
            if relative not in candidates(archive, provider):
                raise ValueError("Refresh the folder selection.")
            path = archive.root / PROVIDERS[provider] / relative
            if path.stat().st_size > 20*1024**2:
                raise ValueError("File exceeds 20 MB.")
            data = path.read_bytes()
            digest = sha256(data).hexdigest()
            batch = plans.setdefault(provider, {})
            try:
                tables = read_tables(provider, path.name, data, plans=batch, ask_pdf=ask_pdf)
            except LayoutRequired as exc:
                raise LayoutRequired(f"{label} needs a layout suggestion from local Qwen.") from exc
            if isinstance(tables, PaymentTables):
                batch[tables.signature] = tables.mapping
            export = recognize(provider, path.suffix.lower(), tables)
            if not export:
                raise ValueError(f"Use Statement Manager to check this layout or remove supplementary files. {label}")
            preview, errors = export.preview(dict(filename=path.name, sha256=digest,
                provider=provider, profile="Unassigned", sheet=export.sheet))
            if errors:
                raise ValueError(f"Check {len(errors)} invalid rows in {label}")
            rows = [o.model_dump(mode="json") for o in preview]
        if digest in seen:
            raise ValueError("Same file selected twice. Choose one copy per export.")
        seen.add(digest)
        records.extend(rows)
    return records


def render(archive, history, show_rows):
    st.header("SBI enrichment")
    st.caption("One row per SBI movement. Match by date, amount and UPI details. "
               "Folder files are read for this run only. Use imported copies for named profiles.")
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
    allowed = st.checkbox("I checked the selected sources for this SBI account and understand that only SBI movements enter the ledger.")
    selection = ("sbi-only", archive.owner, upload.file_id if upload else None, names, allowed, account)
    state = st.session_state
    if state.get("selection") != selection:
        state.pop("run_data", None)
        state.pop("layout_prompt", None)
        state["selection"] = selection
    compare = st.button("Compare transactions", type="primary", disabled=not (allowed and names and (local or upload)))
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
            records = collect(archive, {name: files[name] for name in names}, ask_pdf=ask_pdf)
            scope = sha256(data)
            scope.update(repr((account, sorted(names), sorted({o["sha256"] for o in records}))).encode())
            state.run_data = bank, records, scope.hexdigest()
            if ask_pdf:
                st.rerun()
        except LayoutRequired as exc:
            state.layout_prompt = str(exc)
            st.rerun()
        except (OSError, ValueError, BadZipFile) as exc:
            st.error(str(exc))
    if "run_data" not in state:
        return
    bank, records, scope = state.run_data
    if bank.corrected_cells:
        st.info(f"Resolved Excel precision artifacts in {len(bank.corrected_cells):,} SBI cells. "
                "See the Validation Report for row numbers and fields.")
    decisions = archive.decisions(scope)
    result = reconcile(bank, records, decisions, account)
    for col, label in zip(st.columns(6), ["SBI rows", "Exact", "Confirmed", "Probable", "Ambiguous", "Unmatched"]):
        col.metric(label, len(bank) if label == "SBI rows" else result.counts[label])
    st.caption(f"{len(result.links):,} of {len(bank):,} SBI transactions enriched. "
               "Only exact and confirmed links add UPI details. Extra UPI records are ignored. "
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
        show_rows([dict(Evidence=v, **result.observations[i]) for i, v in options.items()], "choices")
        def option(i):
            o = result.observations[i]
            return f'{o["provider"]} / {o["profile"]} / {o["filename"]} / row {o["row_number"]} / {i[:10]}'
        selected = st.selectbox("Verified observation", list(options), index=None, format_func=option, key="choice-"+k)
        if st.button("Confirm match", disabled=selected is None):
            archive.decide(scope, decisions, k, selected)
            st.rerun()
    if decisions and st.button("Undo last confirmation"):
        archive.decide(scope, decisions, next(reversed(decisions)), None)
        st.rerun()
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
