"""Read-only catalog of explicitly approved analysis-ready workbooks."""
from dataclasses import dataclass
from pathlib import Path
import json

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MAX_ROWS = 100_000
MAX_SELECTED = 16
ALLOWED_AGGS = {"sum", "mean", "min", "max"}
UNITS = {"INR", "paise", "count", "percent", "number", "text", "date", "boolean", "unknown"}


def field(unit, *aggregations):
    return {"unit": unit, "aggregations": list(aggregations)}


MONEY = field("INR", "sum", "mean", "min", "max")
COUNT = field("count", "sum", "mean", "min", "max")
TEXT = field("text")
DATE = field("date")
KNOWN_SHEETS = {
    "Monthly Summary": {
        "grain": "one row per month",
        "description": "Cash inflow/outflow and recognized spending; inflow is NOT income.",
        "columns": {
            "month": TEXT, "total_inflow": MONEY, "total_outflow": MONEY,
            "transaction_count": COUNT, "recognized_spending": MONEY,
            "excluded_outflows": field("unknown"),
            "unclassified_outflows": MONEY, "net_cash_flow": MONEY,
        },
    },
    "Category Breakdown": {
        "grain": "month, spending_type, category",
        "description": "Breakdown of debit and credit by recorded categories; do not equate all debits with expenses.",
        "columns": {
            "month": TEXT, "spending_type": TEXT, "category": TEXT,
            "transactions": COUNT, "debit": MONEY, "credit": MONEY,
        },
    },
    "Daily Spending": {
        "grain": "one row per recorded spending date",
        "description": "Recorded daily spending, not necessarily a complete calendar of all days.",
        "columns": {
            "date": DATE, "month": TEXT, "spending": MONEY, "transaction_count": COUNT,
        },
    },
    "Monthly Trends": {
        "grain": "one row per month",
        "description": "Precomputed month-over-month spending comparisons. Do not sum comparison or percentage columns.",
        "columns": {
            "month": TEXT, "recognized_spending": MONEY,
            "previous_month_spending": field("INR", "min", "max"),
            "spending_change": field("INR", "min", "max"),
            "mom_change_pct": field("percent", "min", "max"),
            "spending_spike": field("boolean"),
        },
    },
    "Classification Coverage": {
        "grain": "month, spending_type",
        "description": "Classification coverage by recorded spending type; not additional transactions.",
        "columns": {
            "month": TEXT, "spending_type": TEXT, "transactions": COUNT, "debit": MONEY,
        },
    },
}


# Transaction/coverage sheets are useful for inspection, but their figures overlap.
# Never sum running balances, review subsets, duplicate candidates, or mixed-unit metrics.
SNAPSHOT = field("INR", "min", "max")
UNKNOWN = field("unknown")
ORDINAL = field("number")
MASTER_COLUMNS = {
    "sequence": ORDINAL, "source_file": TEXT, "excel_row": ORDINAL,
    "date": DATE, "details": TEXT, "reference": UNKNOWN,
    "debit": MONEY, "credit": MONEY, "balance": SNAPSHOT,
    "daily_txn_no": ORDINAL, "daily_source_count": COUNT,
    "transaction_id": TEXT,
}
CATEGORIZED_COLUMNS = {
    "date": DATE, "daily_txn": ORDINAL, "transaction_type": TEXT,
    "category": TEXT, "credit": MONEY, "debit": MONEY, "balance": SNAPSHOT,
}
# The review subset is not an independent ledger. Disable amount aggregation here.
REVIEW_COLUMNS = {
    **MASTER_COLUMNS, "debit": field("INR"), "credit": field("INR"),
    "balance": field("INR"), "daily_source_count": ORDINAL,
    "transaction_type": TEXT, "category": TEXT,
    "classification_confidence": TEXT, "month": TEXT,
}
ENRICHED_COLUMNS = {
    "transaction_id": TEXT, "date": DATE, "daily_txn": ORDINAL,
    "details": TEXT, "direction": TEXT, "credit": MONEY, "debit": MONEY,
    "balance": SNAPSHOT, "original_transaction_type": TEXT,
    "original_category": TEXT, "financial_category": TEXT,
    "financial_subcategory": TEXT, "financial_treatment": TEXT,
    "counterparty": TEXT, "payment_mode": TEXT, "applied_rule_id": TEXT,
    "classification_source": TEXT, "classification_notes": TEXT,
    "review_status": TEXT, "sequence": ORDINAL, "source_file": TEXT,
    "excel_row": ORDINAL, "reference": UNKNOWN, "daily_source_count": ORDINAL,
}
OVERVIEW = {
    "grain": "one row per metric",
    "description": "Workbook metadata; metrics have mixed meanings and units. List values, do not aggregate.",
    "columns": {"metric": TEXT, "value": UNKNOWN},
}
KNOWN_WORKBOOKS = {
    "sbi_monthly_analytics.xlsx": KNOWN_SHEETS,
    "sbi_master_transactions.xlsx": {
        "Master Transactions": {
            "grain": "one row per recorded master transaction",
            "description": "Original ledger cash flows, not confirmed income or expense. Balances are running snapshots.",
            "columns": {**MASTER_COLUMNS, "daily_source_count": ORDINAL},
        },
        "Source Coverage": {
            "grain": "one row per source statement",
            "description": "Source statement coverage can overlap; do not sum transaction_rows across statements.",
            "columns": {"source_file": TEXT, "first_date": DATE, "last_date": DATE,
                        "transaction_rows": field("count", "min", "max"), "status": TEXT},
        },
        "Duplicate Review": {
            "grain": "one row per duplicate review candidate",
            "description": "Potential duplicates for review, not additional transactions.",
            "columns": {"date": DATE, "daily_txn_no": ORDINAL, "reason": TEXT, "source_files": TEXT},
        },
    },
    "sbi_categorized_transactions.xlsx": {
        "Categorized Transactions": {
            "grain": "one row per categorized transaction",
            "description": "Existing categorization may be provisional. Credit/debit are cash flows, not confirmed income/expense. Overlaps master and enriched ledgers.",
            "columns": CATEGORIZED_COLUMNS,
        },
        "Monthly Categories": {
            "grain": "one row per month and recorded category",
            "description": "Precomputed category spending and recorded transaction counts; overlaps other analytics sheets.",
            "columns": {"month": TEXT, "category": TEXT, "transaction_count": COUNT,
                        "total_spent": MONEY},
        },
        "Needs Review": {
            "grain": "one row per transaction needing classification review",
            "description": "Review subset of the master ledger. List or count review records; do not treat as an additional ledger.",
            "columns": REVIEW_COLUMNS,
        },
        "Overview": OVERVIEW,
    },
    "sbi_enriched_transactions.xlsx": {
        "Enriched Transactions": {
            "grain": "one row per enriched transaction",
            "description": "Overlaps master and categorized ledgers. Financial treatment fields may be empty or incomplete; cash flows are not confirmed income/expense.",
            "columns": ENRICHED_COLUMNS,
        },
        "Overview": OVERVIEW,
    },
}


@dataclass(frozen=True)
class Dataset:
    id: str
    path: Path
    sheet: str
    metadata: dict

    @property
    def workbook_id(self):
        return self.id.split("::", 1)[0]

    @property
    def label(self):
        return self.sheet + " | " + self.workbook_id


def _manifest(path):
    """An optional sidecar gives a future workbook explicit column semantics."""
    sidecar = path.with_suffix(".schema.json")
    if not sidecar.is_file():
        return {}
    if sidecar.stat().st_size > 256_000:
        raise ValueError("Schema sidecar is too large")
    obj = json.loads(sidecar.read_text(encoding="utf-8-sig"))
    if not isinstance(obj, dict) or not isinstance(obj.get("sheets"), dict):
        raise ValueError("Schema sidecar must contain a sheets object")
    for sheet, spec in obj["sheets"].items():
        if not isinstance(spec, dict) or not isinstance(spec.get("columns"), dict):
            raise ValueError(f"Invalid sheet schema: {sheet}")
        if not all(isinstance(spec.get(k), str) and spec[k].strip() for k in ("grain", "description")):
            raise ValueError(f"Missing grain or description: {sheet}")
        for name, column in spec["columns"].items():
            if not isinstance(column, dict) or column.get("unit") not in UNITS:
                raise ValueError(f"Invalid unit for {sheet}.{name}")
            agg = column.get("aggregations", [])
            if not isinstance(agg, list) or any(a not in ALLOWED_AGGS for a in agg):
                raise ValueError(f"Invalid aggregations for {sheet}.{name}")
            if agg and column["unit"] not in {"INR", "paise", "count", "percent", "number"}:
                raise ValueError(f"Non-numeric field cannot be aggregated: {sheet}.{name}")
            if column["unit"] == "percent" and "sum" in agg:
                raise ValueError(f"Percentages cannot be summed: {sheet}.{name}")
    return obj["sheets"]


def discover(root=PROJECT_ROOT):
    """Discover explicitly known processed workbooks and future analysis_ready/*.xlsx."""
    root = Path(root).resolve()
    processed = root / "data" / "processed"
    future = root / "data" / "analysis_ready"
    paths = [processed / name for name in KNOWN_WORKBOOKS if (processed / name).is_file()]
    paths += sorted(future.glob("*.xlsx"))
    datasets, warnings = {}, []
    for path in paths:
        if path.name.startswith("~$"):
            continue
        try:
            # Avoid raw_statements, unapproved processed files and external links.
            relative = path.relative_to(root).as_posix()
            if path.is_symlink() or not path.resolve().is_relative_to(root):
                raise ValueError("External or symlinked workbook is not allowed")
            known = KNOWN_WORKBOOKS[path.name] if path.parent == processed else None
            manifest = known if known is not None else _manifest(path)
            with pd.ExcelFile(path, engine="openpyxl") as book:
                for sheet in book.sheet_names:
                    if known is not None and sheet not in known:
                        continue
                    spec = manifest.get(sheet, {
                        "grain": "not declared",
                        "description": "No schema sidecar: preview, list and row count only. Numeric aggregations disabled.",
                        "columns": {},
                    })
                    identifier = f"{relative}::{sheet}"
                    datasets[identifier] = Dataset(identifier, path, sheet, spec)
        except Exception as exc:
            warnings.append(f"{path.name}: {exc}")
    return datasets, warnings


def load_selected(catalog, selected):
    if not selected:
        raise ValueError("Select at least one analysis-ready sheet.")
    if len(selected) > MAX_SELECTED:
        raise ValueError(f"Select at most {MAX_SELECTED} sheets per conversation scope.")
    tables, schema = {}, {}
    for index, identifier in enumerate(dict.fromkeys(selected), start=1):
        if identifier not in catalog:
            raise ValueError("A selected sheet is no longer available. Refresh the catalog.")
        dataset = catalog[identifier]
        if dataset.path.is_symlink() or not dataset.path.is_file():
            raise ValueError("A selected workbook is no longer available.")
        frame = pd.read_excel(dataset.path, sheet_name=dataset.sheet,
                              engine="openpyxl", nrows=MAX_ROWS + 1)
        if len(frame) > MAX_ROWS:
            raise ValueError(f"{dataset.sheet} exceeds the {MAX_ROWS:,}-row prototype limit.")
        if len(frame.columns) > 100:
            raise ValueError(f"{dataset.sheet} exceeds the 100-column prototype limit.")
        columns = dataset.metadata["columns"]
        missing = set(columns) - set(frame.columns)
        if missing:
            raise ValueError(f"{dataset.sheet} schema mismatch; missing: {', '.join(sorted(missing))}")
        alias = f"T{index}"
        fields = {}
        for c in frame.columns:
            info = dict(columns.get(c, field("unknown")))
            info["dtype"] = str(frame[c].dtype)
            # Only known non-sensitive categorical/date values help the planner.
            if c in {"month", "spending_type", "category"} and info["unit"] == "text":
                values = sorted({str(v) for v in frame[c].dropna().unique()})
                if len(values) <= 24:
                    info["values"] = values
            fields[c] = info
        schema[alias] = {
            "id": identifier, "sheet": dataset.sheet, "workbook": dataset.path.name,
            "workbook_id": dataset.workbook_id,
            "grain": dataset.metadata["grain"], "description": dataset.metadata["description"],
            "rows": len(frame), "columns": fields,
        }
        tables[alias] = frame
    return tables, schema
