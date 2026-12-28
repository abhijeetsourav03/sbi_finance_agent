"""Streamlit multi-sheet financial analyst. The original UI remains unchanged."""
import asyncio
import json
from decimal import Decimal

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from autogen_agentchat.messages import TextMessage
from financial_agent.analysis_catalog import discover, load_selected, PROJECT_ROOT, MAX_SELECTED
from financial_agent.analysis_engine import display_value
from financial_agent.analysis_service import AnalysisService, DEFAULT_MODEL
from financial_agent.ui.financial_agent_adapter import FinancialAgentAdapter


st.set_page_config(page_title="SBI Financial AI Assistant", page_icon="💬", layout="wide")


# The overflow rules also work when the browser does not allow a component
# to access the surrounding Streamlit document.
SELECTOR_SCROLL_CSS = """
<style>
[data-testid="stMultiSelect"] [data-baseweb="tag"] {
    max-width: 100% !important;
    min-width: 0 !important;
}
[data-testid="stMultiSelect"] [data-baseweb="tag"] > span:first-child {
    flex: 1 1 auto !important;
    min-width: 0 !important;
    max-width: 100% !important;
    white-space: nowrap !important;
    overflow-x: hidden !important;
    overflow-y: hidden !important;
    text-overflow: ellipsis;
    scrollbar-width: thin;
}
/* Keep the remove control visible while the name itself scrolls. */
[data-testid="stMultiSelect"] [data-baseweb="tag"] > :not(:first-child) {
    flex-shrink: 0 !important;
}
[data-testid="stMultiSelect"] [data-baseweb="tag"]:hover > span:first-child,
[data-testid="stMultiSelect"] [data-baseweb="tag"]:focus-within > span:first-child {
    overflow-x: auto !important;
    text-overflow: clip !important;
}
/* Dropdown choices are rendered outside the sidebar in a BaseWeb portal. */
[role="listbox"] [role="option"],
[data-baseweb="popover"] [role="option"] {
    min-width: 0 !important;
    white-space: nowrap !important;
    overflow-x: hidden !important;
    overflow-y: hidden !important;
    text-overflow: ellipsis;
    scrollbar-width: thin;
}
[role="listbox"] [role="option"] > div,
[data-baseweb="popover"] [role="option"] > div {
    flex: 0 0 auto !important;
    min-width: max-content !important;
    max-width: none !important;
    white-space: nowrap !important;
    overflow: visible !important;
    text-overflow: clip !important;
}
[role="listbox"] [role="option"]:hover,
[role="listbox"] [role="option"]:focus-visible,
[data-baseweb="popover"] [role="option"]:hover,
[data-baseweb="popover"] [role="option"]:focus-visible {
    overflow-x: auto !important;
    text-overflow: clip !important;
}
</style>
"""

# Animate only when the actual name overflows. Hovering a short name does
# nothing. Stop on manual interaction; reset when leaving the name.
# No external scripts, network requests, or workbook data are involved.
SELECTOR_SCROLL_SCRIPT = """
<script>
(() => {
    try {
        const host = window.parent;
        const doc = host.document;
        const key = "__sbiSelectorHoverScroll";
        if (typeof host[key] === "function") host[key]();
        const tagSelector = '[data-testid="stMultiSelect"] [data-baseweb="tag"]';
        const optionSelector = '[role="listbox"] [role="option"], [data-baseweb="popover"] [role="option"]';
        let active = null;
        let frame = 0;
        function match(node) {
            if (!(node instanceof host.Element)) return null;
            const tag = node.closest(tagSelector);
            if (tag) {
                const label = tag.querySelector(":scope > span:first-child");
                return label ? {root: tag, label} : null;
            }
            const option = node.closest(optionSelector);
            return option ? {root: option, label: option} : null;
        }
        function stop(reset) {
            if (frame) host.cancelAnimationFrame(frame);
            frame = 0;
            if (reset && active) {
                active.label.scrollLeft = 0;
                active = null;
            }
        }
        function enter(event) {
            if (event.pointerType === "touch") return;
            const matchResult = match(event.target);
            if (!matchResult || (active && active.root === matchResult.root)) return;
            stop(true);
            const {root, label} = matchResult;
            if (label.scrollWidth <= label.clientWidth + 1) return;
            if (host.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
            active = {root, label};
            let started;
            function tick(now) {
                if (!active || active.root !== root || !root.isConnected) {
                    stop(true);
                    return;
                }
                if (started === undefined) started = now;
                const elapsed = Math.max(0, now - started - 350);
                const distance = label.scrollWidth - label.clientWidth;
                label.scrollLeft = Math.min(distance, elapsed * 0.055);
                if (label.scrollLeft < distance - 1 || elapsed === 0) {
                    frame = host.requestAnimationFrame(tick);
                } else {
                    frame = 0;
                }
            }
            frame = host.requestAnimationFrame(tick);
        }
        function leave(event) {
            if (!active || !active.root.contains(event.target)) return;
            if (event.relatedTarget instanceof host.Node &&
                active.root.contains(event.relatedTarget)) return;
            stop(true);
        }
        function manual(event) {
            if (active && active.root.contains(event.target)) stop(false);
        }
        doc.addEventListener("pointerover", enter);
        doc.addEventListener("pointerout", leave);
        doc.addEventListener("pointerdown", manual);
        doc.addEventListener("wheel", manual, {passive: true});
        const cleanup = () => {
            stop(true);
            doc.removeEventListener("pointerover", enter);
            doc.removeEventListener("pointerout", leave);
            doc.removeEventListener("pointerdown", manual);
            doc.removeEventListener("wheel", manual);
            if (host[key] === cleanup) delete host[key];
        };
        host[key] = cleanup;
        window.addEventListener("pagehide", cleanup, {once: true});
    } catch (error) {
        // If iframe isolation blocks access, native CSS hover scrolling remains.
    }
})();
</script>
"""


def enable_selector_hover_scroll():
    """Add hover-to-scroll behavior without changing selection or analysis."""
    st.markdown(SELECTOR_SCROLL_CSS, unsafe_allow_html=True)
    components.html(SELECTOR_SCROLL_SCRIPT, height=0, scrolling=False)


def render_answer(answer):
    status = answer.get("status")
    if status == "error":
        st.error(answer.get("error", "Analysis failed."))
        return
    if status != "executed":
        st.write(answer.get("message", "Please try another question."))
        return
    for item in answer["findings"]:
        source = f'{item["sheet"]} · {item.get("workbook_id", item["workbook"])}'
        st.markdown(f"**{source}**")
        metric = item.get("column") or "spreadsheet rows"
        op = item["operation"]
        if op == "count_rows":
            title = "Spreadsheet row count"
        elif op == "list":
            title = "Selected records"
        else:
            title = f'{op.capitalize()} of {metric.replace("_", " ")}'
        st.caption(f'{title} • {item["matched_rows"]:,} of {item["source_rows"]:,} source rows matched')
        if item["filters"]:
            st.caption("Filters: " + "; ".join(
                f'{f["column"]} {f["op"]} {f["value"]}' for f in item["filters"]))
        if item.get("numeric_rows", item["matched_rows"]) < item["matched_rows"]:
            st.warning("Missing numeric values were excluded from this calculation.")
        if "value" in item:
            st.metric(title, display_value(item["value"], item["unit"]))
        elif "rows" in item:
            rows = item["rows"]
            if not rows:
                st.info("No matching records.")
            else:
                table = pd.DataFrame(rows, columns=item["columns"])
                if op != "list":
                    present = [r for r in rows if r.get("value") is not None]
                    if len(present) > 1:
                        high = max(present, key=lambda r: Decimal(str(r["value"])))
                        low = min(present, key=lambda r: Decimal(str(r["value"])))
                        def group_label(row):
                            return " / ".join(str(row.get(c) or "(missing)") for c in item["group_by"])
                        st.write(
                            f"Among the displayed groups, the highest value is "
                            f"**{display_value(high['value'], item['unit'])}** "
                            f"({group_label(high)}), and the lowest is "
                            f"**{display_value(low['value'], item['unit'])}** "
                            f"({group_label(low)})."
                        )
                    if (item["group_by"] and len(item["group_by"]) == 1
                        and len(rows) > 1 and item["unit"] in {"INR", "paise", "count", "rows", "percent", "number"}):
                        grouping = item["group_by"][0]
                        chart = table[[grouping, "value"]].copy()
                        chart[grouping] = chart[grouping].fillna("(missing)").astype(str)
                        chart["value"] = chart["value"].map(
                            lambda v: float(Decimal(str(v)) / (100 if item["unit"] == "paise" else 1))
                            if pd.notna(v) else None)
                        label = "INR" if item["unit"] in {"INR", "paise"} else item["unit"]
                        chart = chart.rename(columns={"value": label})
                        st.bar_chart(chart.set_index(grouping))
                    table["value"] = table["value"].map(lambda v: display_value(v, item["unit"]) if pd.notna(v) else "—")
                else:
                    for column, unit in item["units"].items():
                        if unit in {"INR", "paise", "percent"}:
                            table[column] = table[column].map(lambda v: display_value(v, unit) if pd.notna(v) else "—")
                st.dataframe(table, hide_index=True, use_container_width=True)
            if item.get("truncated"):
                st.caption("Only the requested first or ranked subset is shown; additional matching results exist.")
        st.caption("Grain: " + item["grain"])
    st.info(answer["message"])
    with st.expander("Inspect analysis plan and model metrics"):
        st.json({"model": answer.get("model"), "plan": answer.get("plan"),
                 "model_metrics": answer.get("model_metrics")})


def main():
    enable_selector_hover_scroll()
    st.title("SBI Financial AI Assistant")
    st.caption("Read-only analysis of your selected prepared worksheets")

    catalog, warnings = discover(PROJECT_ROOT)
    with st.sidebar:
        st.header("Data sources")
        st.caption("Choose one or more analysis-ready sheets.")
        workbook_options = list(dict.fromkeys(d.workbook_id for d in catalog.values()))
        previous_workbooks = st.session_state.get("analysis_workbooks")
        if previous_workbooks is None:
            st.session_state.analysis_workbooks = workbook_options.copy()
        else:
            known = st.session_state.get("analysis_known_workbooks", workbook_options)
            st.session_state.analysis_workbooks = [
                w for w in workbook_options if w in previous_workbooks or w not in known
            ]
        st.session_state.analysis_known_workbooks = workbook_options
        workbooks = st.multiselect(
            "Available workbooks", workbook_options, key="analysis_workbooks",
            help="Filter the sheet dropdown. You can choose multiple workbooks."
        )
        options = [i for i, ds in catalog.items() if ds.workbook_id in workbooks]
        previous = st.session_state.get("analysis_selected")
        if previous is None:
            default = [i for i in options if catalog[i].sheet == "Monthly Summary"][:1]
            st.session_state.analysis_selected = default or options[:1]
        else:
            # A workbook may have been removed between reruns.
            st.session_state.analysis_selected = [i for i in previous if i in options]
        selected = st.multiselect("Select sheets", options, key="analysis_selected",
                                  format_func=lambda i: catalog[i].label, max_selections=MAX_SELECTED)
        selected_workbooks = len({catalog[i].workbook_id for i in selected})
        st.caption(f"{len(selected)} sheets selected across {selected_workbooks} workbooks.")
        st.caption(f"{len(workbook_options)} workbooks · {len(catalog)} sheets discovered")
        st.caption("Only selected sheets are loaded for a question.")
        st.caption("Hover over long names to scroll; Shift + mouse wheel also works.")
        st.button("Refresh worksheets", help="Rescan the analysis-ready directory.")
        for warning in warnings:
            st.warning(warning)
        available = {d.sheet.lower() for d in catalog.values()}
        missing = [label for label, keyword in (("Loan details", "loan"), ("Fixed expenses", "fixed"))
                   if not any(keyword in name for name in available)]
        if missing:
            st.caption("Awaiting preparation: " + ", ".join(missing))
        st.divider()
        model = st.selectbox("Local Ollama model", [DEFAULT_MODEL, "qwen3:4b"])
        st.caption("Endpoint: 127.0.0.1:11434 · No cloud model")
        clear = st.button("Clear this conversation")

    # Context is isolated by selection and model. Switching back restores that scope.
    scope = (tuple(selected), model)
    if "analysis_threads" not in st.session_state:
        st.session_state.analysis_threads = {}
    threads = st.session_state.analysis_threads
    if clear:
        threads[scope] = []
    messages = threads.setdefault(scope, [])
    if not selected:
        st.info("Select at least one available worksheet to begin. New prepared workbooks are discovered on refresh.")
        st.chat_input("Select a worksheet first", disabled=True)
        return

    with st.expander("Selected worksheets"):
        for key in selected:
            ds = catalog[key]
            st.write(f"**{ds.sheet}** — {ds.workbook_id}")
            st.caption(ds.metadata["grain"] + " · " + ds.metadata["description"])
    if not messages:
        st.caption("Try: “Show total cash inflow across all months”, “Which month had the highest recognized spending?”, or “Compare the monthly spending figures”. Choose sheets that contain the relevant metrics.")
    for message in messages:
        with st.chat_message(message["role"]):
            if message["role"] == "user":
                st.write(message["content"])
            else:
                render_answer(message["content"])

    question = st.chat_input("Ask about the selected financial data…")
    if not question:
        return
    with st.chat_message("user"):
        st.write(question)
    history = []
    for message in messages:
        if message["role"] == "assistant" and message["content"].get("status") == "executed":
            data = message["content"]
            history.append({"question": data["question"], "plan": data["plan"]})
    messages.append({"role": "user", "content": question})
    with st.chat_message("assistant"):
        with st.spinner("Planning and calculating from selected worksheets…"):
            try:
                tables, schema = load_selected(catalog, selected)
                service = AnalysisService(tables, schema, model=model, history=history)
                adapter = FinancialAgentAdapter(service)
                response = asyncio.run(adapter.handle_message(TextMessage(content=question, source="user")))
                answer = json.loads(response.content)
            except Exception as exc:
                answer = {"status": "error", "error": str(exc)}
            render_answer(answer)
    messages.append({"role": "assistant", "content": answer})


if __name__ == "__main__":
    main()
