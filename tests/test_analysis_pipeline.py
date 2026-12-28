"""Tests use invented workbooks and fake planner responses, never bank data."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from financial_agent.analysis_catalog import discover, load_selected, KNOWN_WORKBOOKS
from financial_agent.analysis_engine import execute_plan
from financial_agent.analysis_service import AnalysisService


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        processed = self.root / "data" / "processed"
        processed.mkdir(parents=True)
        self.future = self.root / "data" / "analysis_ready"
        self.future.mkdir()
        self.path = processed / "sbi_monthly_analytics.xlsx"
        summary = pd.DataFrame({
            "month": ["2026-01", "2026-02", "2026-03"],
            "total_inflow": [100.10, 200.20, 0.0],
            "total_outflow": [60.1, 80.2, 10.3],
            "transaction_count": [3, 4, 1],
            "recognized_spending": [50.10, 70.20, None],
            "excluded_outflows": [0, 0, 0],
            "unclassified_outflows": [10.0, 10.0, 10.3],
            "net_cash_flow": [40.0, 120.0, -10.3],
        })
        daily = pd.DataFrame({
            "date": pd.to_datetime(["2026-01-01", "2026-01-02", "2026-02-01"]),
            "month": ["2026-01", "2026-01", "2026-02"],
            "spending": [20.10, 30.0, 70.20],
            "transaction_count": [1, 2, 1],
        })
        with pd.ExcelWriter(self.path, engine="openpyxl") as writer:
            summary.to_excel(writer, sheet_name="Monthly Summary", index=False)
            daily.to_excel(writer, sheet_name="Daily Spending", index=False)
            pd.DataFrame({"secret": [123]}).to_excel(writer, sheet_name="Unapproved", index=False)
        pd.DataFrame({"raw_secret": ["DO_NOT_LOAD"]}).to_excel(
            processed / "sbi_master_transactions.xlsx", index=False)
        self.catalog, warnings = discover(self.root)
        self.assertEqual(warnings, [])
        ids = [i for i, table in self.catalog.items() if table.sheet == "Monthly Summary"]
        ids += [i for i, table in self.catalog.items() if table.sheet == "Daily Spending"]
        self.tables, self.schema = load_selected(self.catalog, ids)

    def tearDown(self):
        self.temp.cleanup()

    def run_query(self, *queries):
        return execute_plan({"kind": "query", "queries": list(queries)}, self.tables, self.schema)

    def test_catalog_only_approved_sheets(self):
        self.assertEqual({d.sheet for d in self.catalog.values()}, {"Monthly Summary", "Daily Spending"})

    def test_all_four_workbooks_and_fourteen_sheets(self):
        processed = self.root / "data" / "processed"
        for workbook, specs in KNOWN_WORKBOOKS.items():
            with pd.ExcelWriter(processed / workbook, engine="openpyxl") as writer:
                for name, spec in specs.items():
                    pd.DataFrame(columns=list(spec["columns"])).to_excel(writer, sheet_name=name, index=False)
                pd.DataFrame({"secret": [1]}).to_excel(writer, sheet_name="Unapproved", index=False)
        catalog, warnings = discover(self.root)
        self.assertEqual(warnings, [])
        self.assertEqual(len(catalog), 14)
        self.assertEqual(len({d.workbook_id for d in catalog.values()}), 4)
        self.assertNotIn("Unapproved", {d.sheet for d in catalog.values()})
        overviews = [d for d in catalog.values() if d.sheet == "Overview"]
        self.assertEqual(len(overviews), 2)
        self.assertNotEqual(overviews[0].label, overviews[1].label)
        tables, schema = load_selected(catalog, list(catalog))
        self.assertEqual(len(tables), 14)
        self.assertEqual(len(schema), 14)

    def test_cross_workbook_query_keeps_provenance_and_scope(self):
        processed = self.root / "data" / "processed"
        path = processed / "sbi_master_transactions.xlsx"
        frame = pd.DataFrame({
            "sequence": [1, 2], "source_file": ["s", "s"], "excel_row": [2, 3],
            "date": ["2026-01-01", "2026-01-02"], "details": ["A", "B"],
            "reference": [None, None], "debit": [0, 25.0], "credit": [100.10, 0],
            "balance": [100.10, 75.10], "daily_txn_no": [1, 1],
            "daily_source_count": [1, 1], "transaction_id": ["txn1", "txn2"],
        })
        frame.to_excel(path, sheet_name="Master Transactions", index=False)
        catalog, warnings = discover(self.root)
        self.assertEqual(warnings, [])
        ids = [next(i for i, d in catalog.items() if d.sheet == name)
               for name in ("Monthly Summary", "Master Transactions")]
        tables, schema = load_selected(catalog, ids)
        plan = {"kind": "query", "queries": [
            {"sheet": "T1", "op": "sum", "column": "total_inflow"},
            {"sheet": "T2", "op": "sum", "column": "credit"},
        ]}
        calls = []
        def fake(prompt, model):
            calls.append(json.loads(prompt))
            return json.dumps(plan), {}
        answer = asyncio.run(AnalysisService(tables, schema, planner=fake).process_question(
            "Compare cash inflow in the monthly summary and master transactions"
        ))
        self.assertEqual(answer["status"], "executed")
        self.assertEqual([a["value"] for a in answer["findings"]], ["300.3", "100.1"])
        self.assertEqual([a["workbook"] for a in answer["findings"]],
                         ["sbi_monthly_analytics.xlsx", "sbi_master_transactions.xlsx"])
        self.assertEqual(set(calls[0]["selected_sheets"]), {"T1", "T2"})
        self.assertEqual(calls[0]["selected_sheets"]["T2"]["workbook"], path.name)
        self.assertNotIn("txn1", json.dumps(calls))
        with self.assertRaises(ValueError):
            execute_plan({"kind": "query", "queries": [
                {"sheet": "T2", "op": "sum", "column": "balance"}]}, tables, schema)

    def test_unknown_workbook_not_added(self):
        pd.DataFrame({"secret": [1]}).to_excel(
            self.root / "data" / "processed" / "other.xlsx", sheet_name="Private", index=False)
        catalog, warnings = discover(self.root)
        self.assertEqual(warnings, [])
        self.assertEqual(set(catalog), set(self.catalog))

    def test_exact_money_and_no_invented_dates(self):
        item = self.run_query({"sheet": "T1", "op": "sum", "column": "total_inflow"})[0]
        self.assertEqual(item["value"], "300.3")
        self.assertEqual(item["matched_rows"], 3)
        self.assertEqual(item["unit"], "INR")

    def test_group_rank_and_nulls(self):
        item = self.run_query({"sheet": "T1", "op": "sum", "column": "recognized_spending",
                               "group_by": ["month"], "sort": "desc"})[0]
        self.assertEqual(item["rows"][0]["month"], "2026-02")
        self.assertEqual(item["rows"][0]["value"], "70.2")
        self.assertIsNone(item["rows"][2]["value"])
        self.assertEqual(item["numeric_rows"], 2)

    def test_date_filter(self):
        item = self.run_query({"sheet": "T2", "op": "sum", "column": "spending",
                               "filters": [{"column": "date", "op": "ge", "value": "2026-01-01"},
                                           {"column": "date", "op": "lt", "value": "2026-02-01"}]})[0]
        self.assertEqual(item["value"], "50.1")

    def test_numeric_filter_and_list(self):
        item = self.run_query({"sheet": "T1", "op": "list", "columns": ["month", "recognized_spending"],
                               "filters": [{"column": "recognized_spending", "op": "gt", "value": 50}],
                               "sort": "desc", "sort_column": "recognized_spending", "limit": 1})[0]
        self.assertEqual(item["rows"][0]["month"], "2026-02")
        self.assertTrue(item["truncated"])

    def test_multiple_sheets_keep_provenance(self):
        a, b = self.run_query({"sheet": "T1", "op": "sum", "column": "recognized_spending"},
                             {"sheet": "T2", "op": "sum", "column": "spending"})
        self.assertEqual(a["value"], b["value"])
        self.assertNotEqual(a["source_id"], b["source_id"])

    def test_unavailable_or_unsafe_queries_rejected(self):
        for query in [
            {"sheet": "T3", "op": "count_rows"},
            {"sheet": "T1", "op": "sum", "column": "excluded_outflows"},
            {"sheet": "T1", "op": "exec", "column": "total_inflow"},
            {"sheet": "T1", "op": "sum", "column": "balance"},
            {"sheet": "T1", "op": "count_rows", "join": "T2"},
            {"sheet": "T1", "op": "list", "columns": ["month"], "limit": 1000},
        ]:
            with self.subTest(query=query):
                with self.assertRaises(ValueError):
                    self.run_query(query)

    def test_count_rows_not_transaction_count(self):
        a, b = self.run_query({"sheet": "T1", "op": "count_rows"},
                             {"sheet": "T1", "op": "sum", "column": "transaction_count"})
        self.assertEqual(a["value"], 3)
        self.assertEqual(b["value"], "8")
        self.assertEqual(a["unit"], "rows")

    def test_future_workbook_metadata_contract(self):
        path = self.future / "loans.xlsx"
        pd.DataFrame({"loan_name": ["L1", "L2"], "outstanding": [1000.10, 2000.20]}).to_excel(
            path, sheet_name="Loan Details", index=False)
        catalog, warnings = discover(self.root)
        self.assertEqual(warnings, [])
        identifier = next(i for i, d in catalog.items() if d.sheet == "Loan Details")
        tables, schema = load_selected(catalog, [identifier])
        plan = {"kind": "query", "queries": [{"sheet": "T1", "op": "sum", "column": "outstanding"}]}
        with self.assertRaises(ValueError):
            execute_plan(plan, tables, schema)
        path.with_suffix(".schema.json").write_text(json.dumps({"sheets": {
            "Loan Details": {
                "grain": "one row per loan",
                "description": "Outstanding principal snapshot (same date)",
                "columns": {
                    "loan_name": {"unit": "text", "aggregations": []},
                    "outstanding": {"unit": "INR", "aggregations": ["sum", "min", "max"]},
                },
            }
        }}), encoding="utf-8")
        catalog, warnings = discover(self.root)
        self.assertEqual(warnings, [])
        tables, schema = load_selected(catalog, [identifier])
        self.assertEqual(execute_plan(plan, tables, schema)[0]["value"], "3000.3")

    def test_model_repair_and_followup_context(self):
        calls = []
        valid = {"kind": "query", "queries": [{"sheet": "T1", "op": "sum", "column": "total_inflow"}]}

        def fake(prompt, model):
            calls.append(json.loads(prompt))
            return (json.dumps({"kind": "query", "queries": [{"sheet": "T4", "op": "count_rows"}]})
                    if len(calls) == 1 else json.dumps(valid)), {"eval_count": 10}

        history = [{"question": "Show February.", "plan": valid}]
        service = AnalysisService(self.tables, self.schema, history=history, planner=fake)
        result = asyncio.run(service.process_question("How about all months?"))
        self.assertEqual(result["status"], "executed")
        self.assertEqual(result["findings"][0]["value"], "300.3")
        self.assertEqual(len(calls), 2)
        self.assertIn("validation_error", calls[1])
        self.assertEqual(calls[0]["recent_turns"], history)
        self.assertNotIn("DO_NOT_LOAD", json.dumps(calls))
        self.assertNotIn("300.3", json.dumps(calls))

    def test_income_guard_no_model_call(self):
        def fake(*args):
            self.fail("Model should not be called for unsupported income claim.")
        service = AnalysisService(self.tables, self.schema, planner=fake)
        result = asyncio.run(service.process_question("What is my total income?"))
        self.assertEqual(result["status"], "clarify")
        self.assertIn("not declare", result["message"])

    def test_unrequested_date_filter_repaired(self):
        calls = []
        query = {"sheet": "T1", "op": "sum", "column": "total_inflow"}
        def fake(prompt, model):
            calls.append(json.loads(prompt))
            q = dict(query)
            if len(calls) == 1:
                q["filters"] = [{"column": "month", "op": "eq", "value": "2026-01"}]
            return json.dumps({"kind": "query", "queries": [q]}), {}
        service = AnalysisService(self.tables, self.schema, planner=fake)
        result = asyncio.run(service.process_question("What is my total cash inflow?"))
        self.assertEqual(result["status"], "executed")
        self.assertEqual(result["findings"][0]["value"], "300.3")
        self.assertIn("date or month filter", calls[1]["validation_error"])

    def test_expense_not_unfiltered_outflow(self):
        query = {"kind": "query", "queries": [{"sheet": "T1", "op": "sum", "column": "total_outflow"}]}
        service = AnalysisService(self.tables, self.schema, planner=lambda *args: (json.dumps(query), {}))
        result = asyncio.run(service.process_question("What is my total expense?"))
        self.assertEqual(result["status"], "error")
        self.assertIn("not total expense", result["error"])

    def test_model_failure_is_reported(self):
        def offline(*args):
            raise RuntimeError("Ollama unavailable")
        service = AnalysisService(self.tables, self.schema, planner=offline)
        result = asyncio.run(service.process_question("Total inflow"))
        self.assertEqual(result["status"], "error")
        self.assertIn("unavailable", result["error"])

    def test_invalid_plan_exhausts_repair(self):
        service = AnalysisService(self.tables, self.schema, planner=lambda *args: ("not JSON", {}))
        result = asyncio.run(service.process_question("Total inflow"))
        self.assertEqual(result["status"], "error")
        self.assertIn("one repair", result["error"])


if __name__ == "__main__":
    unittest.main()
