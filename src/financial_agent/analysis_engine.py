"""Validated plans, deterministic local execution and source-labelled evidence.

No arbitrary code, SQL, filesystem paths, or tools are supplied to the model.
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
import math

import pandas as pd

MAX_QUERIES = 6
MAX_FILTERS = 8
MAX_RESULTS = 60
NUMERIC_UNITS = {"INR", "paise", "count", "percent", "number"}
OPERATIONS = {"sum", "mean", "min", "max", "count_rows", "list"}
FILTER_OPS = {"eq", "ne", "gt", "ge", "lt", "le", "contains"}


def _decimal(value):
    try:
        n = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("Non-numeric data encountered.")
    if not n.is_finite():
        raise ValueError("Non-finite numeric data encountered.")
    return n


def _numeric(value, unit):
    n = _decimal(value)
    if unit == "INR":
        cents = n * 100
        rounded = cents.to_integral_value(rounding=ROUND_HALF_UP)
        if abs(cents - rounded) > Decimal("0.0001"):
            raise ValueError("INR value has unsupported sub-paise precision.")
        return rounded / 100
    if unit in {"paise", "count"} and n != n.to_integral_value():
        raise ValueError(f"Expected integer {unit} values.")
    return n


def scalar(value):
    if value is None or pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, "f")
    if hasattr(value, "item"):
        return scalar(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (str, bool, int, float)):
        return value
    return str(value)


def _filter(frame, condition, fields):
    if not isinstance(condition, dict) or set(condition) != {"column", "op", "value"}:
        raise ValueError("Invalid filter structure.")
    column, op, value = condition["column"], condition["op"], condition["value"]
    if not isinstance(column, str) or column not in fields or op not in FILTER_OPS:
        raise ValueError("Unknown filter column or operation.")
    if value is None or not isinstance(value, (str, int, float, bool)):
        raise ValueError("Filter value must be a non-null scalar.")
    series = frame[column]
    unit = fields[column]["unit"]
    if op == "contains":
        if unit in NUMERIC_UNITS or unit in {"date", "boolean"} or not isinstance(value, str):
            raise ValueError("contains is only supported for text.")
        mask = series.astype("string").str.contains(value, case=False, regex=False, na=False)
        return frame[mask]
    if unit == "date" or pd.api.types.is_datetime64_any_dtype(series):
        if not isinstance(value, str):
            raise ValueError("Date filters require an ISO date string.")
        a = pd.to_datetime(series, errors="raise")
        b = pd.Timestamp(value)
    elif unit == "boolean" or pd.api.types.is_bool_dtype(series):
        if type(value) is not bool or op not in {"eq", "ne"}:
            raise ValueError("Boolean filters require true or false and eq/ne.")
        a, b = series, value
    elif unit in NUMERIC_UNITS or pd.api.types.is_numeric_dtype(series):
        if type(value) is bool:
            raise ValueError("Expected numeric filter value.")
        a = series.map(lambda x: _numeric(x, unit) if pd.notna(x) else None)
        b = _numeric(value, unit)
    else:
        if not isinstance(value, str) or op not in {"eq", "ne", "gt", "ge", "lt", "le"}:
            raise ValueError("Expected text filter value.")
        # Month labels (YYYY-MM) sort lexicographically; other string comparisons are literal.
        a, b = series.astype("string"), value
    operations = {"eq": a.eq, "ne": a.ne, "lt": a.lt, "le": a.le, "gt": a.gt, "ge": a.ge}
    mask = operations[op](b) & series.notna()
    return frame[mask.fillna(False)]


def _aggregate(series, op, unit):
    vals = [_numeric(v, unit) for v in series.dropna()]
    if not vals:
        return None
    if op == "sum":
        return sum(vals, Decimal(0))
    if op == "mean":
        return sum(vals, Decimal(0)) / len(vals)
    if op == "min":
        return min(vals)
    if op == "max":
        return max(vals)
    raise ValueError("Unsupported aggregation.")


def _names(value, fields, maximum, label):
    if not isinstance(value, list) or len(value) > maximum or any(
        not isinstance(c, str) or c not in fields for c in value
    ) or len(value) != len(set(value)):
        raise ValueError(f"Invalid {label}.")
    return value


def execute_query(query, tables, schema):
    if not isinstance(query, dict):
        raise ValueError("Each query must be an object.")
    allowed = {"sheet", "op", "column", "filters", "group_by", "columns", "sort", "limit", "sort_column"}
    if set(query) - allowed:
        raise ValueError("Unrecognized query field.")
    alias, op = query.get("sheet"), query.get("op")
    if not isinstance(alias, str) or alias not in tables or op not in OPERATIONS:
        raise ValueError("Unknown selected sheet or operation.")
    spec, frame = schema[alias], tables[alias]
    fields = spec["columns"]
    filters = query.get("filters", [])
    if not isinstance(filters, list) or len(filters) > MAX_FILTERS:
        raise ValueError("Too many or invalid filters.")
    for condition in filters:
        frame = _filter(frame, condition, fields)
    group = _names(query.get("group_by", []), fields, 2, "group_by")
    limit = query.get("limit", 30)
    if type(limit) is not int or not 1 <= limit <= MAX_RESULTS:
        raise ValueError(f"limit must be between 1 and {MAX_RESULTS}.")
    sort = query.get("sort", "none")
    if sort not in {"asc", "desc", "none"}:
        raise ValueError("Invalid sort.")
    evidence = {
        "sheet": spec["sheet"], "workbook": spec["workbook"], "source_id": spec["id"],
        "workbook_id": spec.get("workbook_id", spec["workbook"]),
        "grain": spec["grain"], "operation": op, "filters": filters, "matched_rows": len(frame),
        "source_rows": spec["rows"], "group_by": group,
    }
    if op == "list":
        if group:
            raise ValueError("list cannot use group_by.")
        columns = _names(query.get("columns", []), fields, 12, "columns")
        if not columns:
            raise ValueError("list requires explicit columns.")
        sort_column = query.get("sort_column")
        if sort != "none":
            if sort_column not in columns:
                raise ValueError("list sort_column must be an output column.")
            frame = frame.sort_values(sort_column, ascending=sort == "asc", na_position="last")
        evidence.update({"columns": columns, "units": {c: fields[c]["unit"] for c in columns},
                         "rows": [{c: scalar(row[c]) for c in columns}
                                  for _, row in frame[columns].head(limit).iterrows()],
                         "truncated": len(frame) > limit})
        return evidence
    if "sort_column" in query or "columns" in query:
        raise ValueError("columns and sort_column are for list only.")
    column = query.get("column")
    if op == "count_rows":
        if column is not None:
            raise ValueError("count_rows does not take a column.")
        unit = "rows"
    else:
        if not isinstance(column, str) or column not in fields:
            raise ValueError("Unknown aggregation column.")
        unit = fields[column]["unit"]
        if unit not in NUMERIC_UNITS or op not in fields[column].get("aggregations", []):
            raise ValueError(f"{op} is not allowed for {column}; see its declared aggregation policy.")
    if set(group) & {"value", "matched_rows", "numeric_rows"}:
        raise ValueError("Grouping field conflicts with an evidence column name.")
    if column in group:
        raise ValueError("Cannot group and aggregate by the same column.")

    def summarize(part):
        return len(part) if op == "count_rows" else _aggregate(part[column], op, unit)

    evidence.update({"column": column, "unit": unit,
                     "numeric_rows": len(frame) if op == "count_rows" else int(frame[column].notna().sum())})
    if not group:
        evidence["value"] = scalar(summarize(frame))
        return evidence
    rows = []
    # dropna=False retains unclassified or missing group values instead of hiding them.
    for key, part in frame.groupby(group[0] if len(group) == 1 else group, dropna=False, sort=False):
        keys = (key,) if len(group) == 1 else key
        rows.append((dict(zip(group, map(scalar, keys))), summarize(part), len(part),
                     len(part) if op == "count_rows" else int(part[column].notna().sum())))
    if sort != "none":
        present = [r for r in rows if r[1] is not None]
        missing = [r for r in rows if r[1] is None]
        rows = sorted(present, key=lambda r: r[1], reverse=sort == "desc") + missing
    evidence.update({"columns": group + ["value", "matched_rows", "numeric_rows"],
                     "rows": [{**keys, "value": scalar(value), "matched_rows": n, "numeric_rows": numeric}
                              for keys, value, n, numeric in rows[:limit]],
                     "truncated": len(rows) > limit, "group_count": len(rows)})
    return evidence


def execute_plan(plan, tables, schema):
    if not isinstance(plan, dict) or set(plan) != {"kind", "queries"} or plan["kind"] != "query":
        raise ValueError("Planner must return a query plan with kind and queries.")
    queries = plan["queries"]
    if not isinstance(queries, list) or not 1 <= len(queries) <= MAX_QUERIES:
        raise ValueError(f"Use between 1 and {MAX_QUERIES} queries.")
    return [execute_query(query, tables, schema) for query in queries]


def parse_plan(text):
    if not isinstance(text, str) or len(text) > 24_000:
        raise ValueError("Invalid or oversized planner response.")
    return json.loads(text)


def display_value(value, unit):
    if value is None:
        return "No matching numeric values"
    if unit in {"INR", "paise"}:
        n = Decimal(str(value)) / (100 if unit == "paise" else 1)
        return f"₹{n:,.2f}"
    if unit == "percent":
        return f"{Decimal(str(value)):,.2f}%"
    if unit in {"number", "count", "rows"}:
        n = Decimal(str(value))
        return f"{n:,.0f}" if n == n.to_integral_value() else f"{n:,.2f}"
    return str(value)
