"""Statement Manager controls for adaptive review and schema history."""
import csv
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path

import streamlit as st
from pydantic import ValidationError

from ..discovery import DocumentPlan, describe, FIELDS
from ..extraction import extract
from ..enrichment import rupees
from ..workflow import approve, history, memory, propose, workbook_bytes


def schema_view(archive):
    st.header("Learned schemas")
    schemas = memory(archive)
    st.caption("Approved versions are scoped to this workspace, provider, profile and file type.")
    if not schemas:
        st.info("No approved adaptive layouts yet.")
    for row in schemas:
        with st.expander(f'{row["provider"]} / {row["profile"]} / {row["suffix"]} / '
                         f'{row["signature"][:10]} / version {row["version"]}'):
            st.text(f'Approved {row["created"]} UTC. Last used {row["last_used"]} UTC.')
            st.json(json.loads(row["plan"]))
            st.json(json.loads(row["statistics"]))
    with archive.connect() as db:
        previous = [dict(r) for r in db.execute(
            "SELECT provider,profile,suffix,version,signature,config FROM layouts ORDER BY rowid DESC")]
        runs = [dict(r) for r in db.execute(
            "SELECT created,action,version,metrics,statistics FROM processing_runs ORDER BY id DESC")]
    if previous:
        with st.expander("Previously approved column and PDF layouts"):
            st.dataframe(previous, hide_index=True, alt="Approved legacy header and payment layouts")
    if runs:
        attempts = [r for r in runs if r["action"] in ("review","preview")]
        requests = [json.loads(r["metrics"]) for r in runs]
        st.caption(f'{sum(m.get("calls",0) for m in requests)} recorded model calls / '
                   f'{sum(m.get("reused",False) for m in requests)} reused proposals / '
                   f'{sum(r["action"]=="review" for r in attempts)} review events')
        with st.expander("Processing history"):
            st.dataframe(runs, hide_index=True, alt="Processing events and validation statistics")


def csv_bytes(records, version):
    text = StringIO(newline="")
    writer = csv.writer(text)
    keys = list(records[0])
    writer.writerow(["amount_inr" if k=="amount_paise" else k for k in keys]+["configuration_version"])
    for row in records:
        values = []
        for k in keys:
            v = row[k]
            if k=="amount_paise":
                v = f"{v//100}.{v%100:02}"
            if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")):
                v = "'"+v
            values.append(v)
        writer.writerow(values+[version])
    return text.getvalue().encode("utf-8-sig")


def downloads(archive, item):
    digest = item["digest"]
    runs = history(archive,digest)
    current = next((r for r in runs if r["action"] in ("import","reprocess")), None)
    version = current["version"] if current else 1
    if current:
        stats = json.loads(current["statistics"])
        st.caption(f'Configuration v{version} / Validation {stats["validation"]} / '
                   f'{stats["review"]} review flags')
    stem = Path(item["filename"]).stem
    left,right = st.columns(2)
    left.download_button("Download normalized Excel", lambda: workbook_bytes(archive,digest),
                         stem+"-normalized.xlsx",on_click="ignore")
    right.download_button("Download normalized CSV", lambda: csv_bytes(archive.records(digest),version),
                          stem+"-normalized.csv",mime="text/csv",on_click="ignore",
                          help="CSV includes standard fields. Use Excel for original source fields and exact text identifiers.")
    if runs:
        with st.expander("Extraction and validation history"):
            st.dataframe([{k:r[k] for k in ("created","action","version","metrics","statistics")} for r in runs],
                         hide_index=True,alt="Model usage, validation results and approvals")


def adaptive(archive, item, tables, show_rows, *, revision=False):
    digest = item["digest"]
    key = "adaptive-"+archive.owner+digest+str(revision)
    state = st.session_state
    description, signature = describe(tables)
    if not revision and key not in state:
        state[key] = propose(archive,digest,allow_ai=False)
    if revision and key not in state:
        previous = json.loads(item["config"])
        if "schema_version" in previous:
            state[key] = (DocumentPlan.model_validate(previous),None,dict(calls=0,reused=True))
        else:
            state[key] = None
    if not revision and not st.toggle("Adaptive document review", value=bool(state[key]), key=key+"-enabled",
            help="Use for unfamiliar columns, signed amounts and multiple tables. The manual mapper stays available."):
        return False
    st.subheader("Adaptive document review")
    st.text(f"Structure {signature[:16]} / {len(tables)} tables / {item['provider']}")
    with st.expander("Inspect layout and masked samples"):
        st.json(description)
        for name,table in tables.items():
            st.text(name)
            st.dataframe(table[:8],hide_index=True,alt="First eight rows of the original source table")
    model = st.text_input("Installed local Ollama model",value=os.getenv("STATEMENT_MODEL","qwen2.5-coder:3b"),
                          key=key+"-model")
    clarification = st.text_input("Clarify the format or payment conventions",key=key+"-hint",max_chars=500,
                                  placeholder="For example, negative amounts are debits and dates are day first.")
    st.caption("Only structural details, provider titles, worksheet labels, candidate headers, masked sample types, up to three masked examples per header and your clarification go to localhost. "
               "Check the layout above and omit private values from clarifications.")
    if st.button("Discover with local Ollama",key=key+"-ask"):
        state[key] = None
        with st.spinner("Validating a local layout proposal"):
            state[key] = propose(archive,digest,model=model,clarification=clarification)
        state.pop(key+"-editor",None)
    if state[key] is None:
        st.info("No compatible approved plan. Request discovery or enter a plan below.")
        with st.expander("Enter extraction settings manually"):
            template = {"document_type":"bank_statement" if item["provider"] in ("SBI","Other bank") else "upi_statement",
                        "provider":item["provider"], "source_format":Path(item["filename"]).suffix.lower()[1:],
                        "currency":"INR","tables":[dict(sheet=0,header=0,columns=["date","amount","direction"],
                                                      direction="explicit",date_format="ISO")]}
            st.text(", ".join(FIELDS))
            raw = st.text_area("Manual plan", json.dumps(template,indent=2),key=key+"-manual",height=250)
            if st.button("Check manual plan",key=key+"-check"):
                try:
                    proposed = DocumentPlan.model_validate_json(raw)
                except ValidationError:
                    st.error("Check the plan fields, required amount roles and direction strategy.")
                    return True
                state[key] = (proposed,None,dict(reused=False,calls=0))
                state.pop(key+"-editor",None)
                st.rerun()
        return True
    plan, _, metrics = state[key]
    st.caption(f'Approved layout reused: {metrics["reused"]} / Model calls: {metrics["calls"]} / '
               f'Elapsed: {metrics.get("elapsed_ms",0)} ms')
    st.text(f"Document type {plan.document_type} / Suggested provider {plan.provider}")
    if metrics.get("original_direction"):
        st.warning("The model's sign convention disagreed with both printed totals. "
                   "The opposite convention matched the count and both totals. "
                   "Check the proposed signs against the original before approval.")
    if plan.ambiguities:
        st.warning("Resolve these questions and clear the ambiguities list in the corrected plan.")
        for warning in plan.ambiguities:
            st.text(warning)
    with st.expander("Correct extraction settings"):
        st.caption("Sheet and header indices start at zero. Each column has one role. "
                   "Use extra to retain a source column without mapping it. Signed options describe positive amounts.")
        st.text(", ".join(FIELDS))
        raw = st.text_area("Validated JSON settings",value=plan.model_dump_json(indent=2),
                           key=key+"-editor",height=320)
    try:
        corrected = DocumentPlan.model_validate_json(raw)
        result = extract(item,tables,corrected)
    except ValidationError as exc:
        st.error("Invalid settings. "+str(exc.errors(include_input=False)[0]["msg"]))
        return True
    except ValueError as exc:
        st.error(str(exc))
        return True
    if corrected.document_type=="bank_statement" and item["provider"] not in ("SBI","Other bank","Other"):
        st.error("This UPI provider was classified as a bank. Check document_type in the settings.")
        return True
    if corrected.document_type=="upi_statement" and item["provider"] in ("SBI","Other bank"):
        st.error("This bank was classified as UPI. Check document_type in the settings.")
        return True
    for rule in corrected.tables:
        name = list(tables)[rule.sheet]
        headers = tables[name][rule.header]
        st.text(f"{name} / header row {rule.header+1} / {rule.direction} / {rule.date_format} / {rule.unit}")
        st.dataframe([{"Source column":h,"Mapped field":f} for h,f in zip(headers,rule.columns)],
                     hide_index=True,alt="Source headers and proposed transaction fields")
    if result.skipped:
        with st.expander(f"{len(result.skipped)} non-payment rows"):
            st.dataframe([dict(Table=t,Row=n,Reason=r) for t,n,r in result.skipped],
                         hide_index=True,alt="Headers, metadata, summaries and blank rows")
    if result.errors:
        st.error("Validation failed. No changes to active records.")
        st.text("\n".join(result.errors[:50]))
        return True
    records = [r.model_dump(mode="json") for r in result.records]
    days = [r.transaction_date for r in result.records]
    st.caption(f"{len(records)} records / {min(days)} to {max(days)} / "
               f"Debit {rupees(result.totals['debit'])} / Credit {rupees(result.totals['credit'])}")
    if result.complete:
        st.success("Independent transaction counts and totals verified.")
    else:
        st.warning("Limited validation evidence. Confirm the date, amount unit, direction and balances.")
    st.text("Checks passed: "+(", ".join(result.checks) or "Row structure and field types"))
    missing = [k for k in records[0] if all(r[k] is None for r in records)]
    st.text("Unavailable fields: "+(", ".join(missing) or "None"))
    show_rows(records,key)
    if any(rule.direction.startswith("positive") for rule in corrected.tables):
        if not st.checkbox("I verified which sign means debit against the statement.",key=key+"-sign-"+sha256(corrected.model_dump_json().encode()).hexdigest()):
            return True
    label = "Approve corrected version and replace active records" if revision else "Approve layout and import"
    if st.button(label,type="primary",key=key+"-approve"):
        approve(archive,digest,corrected,reprocess=revision)
        for k in ("active_digest","tables","run_data",key):
            state.pop(k,None)
        st.rerun()
    return True
