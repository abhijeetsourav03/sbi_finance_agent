"""Map one user-selected table to strictly validated source observations."""
import re
from datetime import date, datetime, time
from decimal import Decimal
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .formats import Table


class Observation(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    observation_id: str
    canonical_transaction_id: str | None = None
    provider: str
    profile: str
    filename: str
    sha256: str
    sheet: str
    row_number: int
    transaction_date: date
    transaction_time: time | None
    amount_paise: int = Field(gt=0, le=2**63 - 1)
    direction: Literal["credit", "debit"]
    source_record_id: str | None = None
    status: str | None = None
    narration: str | None = None
    bank_reference: str | None = None
    upi_transaction_id: str | None = None
    upi_reference: str | None = None
    counterparty: str | None = None
    merchant: str | None = None
    vpa: str | None = None
    payment_method: str | None = None
    mcc: str | None = None
    notes: str | None = None
    provider_tag: str | None = None


ALIASES = {
    "date": ("date", "transaction_date", "event_time", "datetime",
             "txn_date", "paid_on", "date_time", "transaction_date_time"),
    "time": ("time", "transaction_time"),
    "amount": ("amount", "amount_inr", "amount_paise", "transaction_amount",
               "transaction_value", "txn_amount", "amount_rs"),
    "direction": ("direction", "payment_direction", "dr_cr", "cr_dr", "debit_credit", "credit_debit"),
    "debit": ("debit", "withdrawal", "debit_amount", "withdrawal_amount", "debit_inr"),
    "credit": ("credit", "deposit", "credit_amount", "deposit_amount", "credit_inr"),
    "source_record_id": ("transaction_id", "source_record_id", "record_id"),
    "status": ("status", "transaction_status"),
    "narration": ("narration", "details", "description"),
    "bank_reference": ("bank_reference", "reference", "utr", "utr_number", "bank_ref_no"),
    "upi_transaction_id": ("upi_transaction_id",),
    "upi_reference": ("upi_reference", "upi_reference_number"),
    "counterparty": ("counterparty", "counterparty_name", "paid_to", "beneficiary", "receiver"),
    "merchant": ("merchant", "merchant_name"), "vpa": ("vpa", "upi_vpa"),
    "payment_method": ("payment_method", "paid_via", "payment_mode"),
    "mcc": ("mcc", "merchant_category_code", "merchant_category_code_mcc", "mcc_code"),
    "provider_tag": ("provider_tag", "tag", "tags", "category", "transaction_category", "spending_category", "spend_category", "payment_category"),
    "notes": ("notes", "transaction_remarks", "remarks"),
}


def label(value: str) -> str:
    """Normalize header spelling, retaining currency and unit information."""
    text = value.casefold().replace("\u20b9", " inr ").replace("&", " ")
    return re.sub(r"[\s_./()\-]+", "_", text).strip("_")


def suggest(headers: list[str]) -> dict[str, int]:
    names = [label(s) for s in headers]
    result = {}
    for field, aliases in ALIASES.items():
        hits = [i for i, name in enumerate(names) if name in aliases]
        if len(hits) == 1:
            result[field] = hits[0]
    return result


def paise(value: str, unit: str) -> int:
    if unit == "paise":
        if not re.fullmatch(r"[0-9]{1,19}", value):
            raise ValueError("Expected whole paise.")
        return int(value)
    if unit != "INR" or not re.fullmatch(
        r"(?:₹\s*|INR\s*)?(?:[0-9]{1,17}|[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,2}(?:,[0-9]{2})+,[0-9]{3})(?:\.[0-9]{1,2})?", value
    ) or len(value) > 32:
        raise ValueError("Expected a positive INR amount with at most two decimal places.")
    return int(Decimal(value.replace(",", "").replace("₹", "").replace("INR", "")) * 100)


def temporal(value: str, clock: str, order: str) -> tuple[date, time | None]:
    try:
        parts = re.split("[T ]", value, maxsplit=1)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", parts[0]):
            day = date.fromisoformat(parts[0])
        else:
            fmt = {"DMY": "%d/%m/%Y", "MDY": "%m/%d/%Y"}[order]
            day = datetime.strptime(parts[0].replace("-", "/"), fmt).date()
        if len(parts) == 2:
            if clock or not parts[1]:
                raise ValueError
            clock = parts[1]
        return day, time.fromisoformat(clock) if clock else None
    except (ValueError, KeyError):
        raise ValueError("Check date order and 24-hour time.") from None


def normalize(table: Table, header: int, mapping: dict[str, int], unit: str,
              order: str, source: dict) -> tuple[list[Observation], dict[int, str]]:
    """Row numbers are 1-based logical records. Report every invalid nonblank row."""
    if not 0 <= header < len(table):
        raise ValueError("Select a valid header row.")
    fields = set(mapping)
    if fields - ALIASES.keys() or "date" not in fields:
        raise ValueError("Map the transaction date.")
    if len(set(mapping.values())) != len(mapping) or any(
        type(i) is not int or not 0 <= i < len(table[header]) for i in mapping.values()
    ):
        raise ValueError("Choose a distinct source column for each mapping.")
    for field in fields & {"amount", "credit", "debit"}:
        label = table[header][mapping[field]].casefold()
        if ("paise" in label and unit != "paise") or ("inr" in label and unit != "INR"):
            raise ValueError("Selected unit conflicts with the column label.")
    split = bool(fields & {"credit", "debit"})
    if split and fields & {"direction", "amount"}:
        raise ValueError("Choose either split columns or amount with direction.")
    if not split and not {"amount", "direction"} <= fields:
        raise ValueError("Map amount and direction, or debit and credit columns.")
    records, errors = [], {}
    for number, row in enumerate(table[header + 1:], header + 2):
        if not any(s.strip() for s in row):
            continue
        try:
            if len(row) > len(table[header]) and any(row[len(table[header]):]):
                raise ValueError("Extra cells beyond the header.")
            values = {k: row[i].strip() if i < len(row) else "" for k, i in mapping.items()}
            day, clock = temporal(values.pop("date"), values.pop("time", ""), order)
            if split:
                amounts = {k: paise(values.pop(k), unit) for k in ("credit", "debit") if values.get(k)}
                values.pop("credit", None)
                values.pop("debit", None)
                positives = [(k, v) for k, v in amounts.items() if v]
                if len(positives) != 1:
                    raise ValueError("Expected exactly one positive debit or credit.")
                direction, amount = positives[0]
            else:
                direction = values.pop("direction").casefold()
                direction = {
                    "dr": "debit", "cr": "credit", "paid": "debit",
                    "sent": "debit", "received": "credit",
                }.get(direction, direction)
                amount = paise(values.pop("amount"), unit)
            if direction not in ("credit", "debit") or not 0 < amount < 2**63:
                raise ValueError("Check positive amount and direction (credit/debit or CR/DR).")
            key = f"{source['sha256']}:{source['sheet']}:{number}"
            records.append(Observation(
                observation_id=sha256(key.encode()).hexdigest(), row_number=number,
                transaction_date=day, transaction_time=clock, amount_paise=amount,
                direction=direction, **source, **{k: v or None for k, v in values.items()}))
        except ValueError as exc:
            errors[number] = str(exc) if type(exc) is ValueError else "Invalid transaction fields."
    if not records and not errors:
        raise ValueError("No transaction rows below the header.")
    return records, errors
