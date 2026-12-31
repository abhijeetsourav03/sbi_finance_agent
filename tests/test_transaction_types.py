"""Unseen statement wording, arbitrary counterparties and synthetic merchant codes."""
from hashlib import sha256

import pytest

from src.statement_manager.categories import suggest_categories
from src.statement_manager.enrichment import reconcile
from src.statement_manager.normalize import normalize, suggest
from src.statement_manager.party import merchant_category, unknown_businesses
from src.statement_manager.transaction_types import MCC, PHRASES, transaction_hint


def comparison(details, side="debit", **payment):
    row = dict(transaction_id="bank", details=details, date="2026-01-02", reference="",
               debit=None, credit=None, balance=100000)
    row[side] = 1250
    records = []
    if payment:
        header = ["Date", "Amount", "Direction", "Merchant Category Code (MCC)", "merchant",
                  "description", "notes", "provider_tag"]
        cells = ["02/01/2026", "12.50", side, payment.pop("mcc", "")]
        cells.extend(payment.get(k, "") for k in header[4:])
        source = dict(provider="Synthetic", profile="Test", filename="statement.csv",
                      sha256=sha256(b"synthetic").hexdigest(), sheet="Payments")
        rows, errors = normalize([header, cells], 0, suggest(header), "INR", "DMY", source)
        assert not errors
        records = [r.model_dump(mode="json") for r in rows]
    result = reconcile({"bank": row}, records)
    suggest_categories(result)
    assert not result.categories
    return result


@pytest.mark.parametrize("side,text,expected", [
    ("debit", "ATM WDL 3330123 ANY TOWN", "Cash withdrawal"),
    ("debit", "ATM-WITHDRAWAL FEE", "Bank fees"),
    ("debit", "NACH/Loan EMI/000111", "Loan repayment"),
    ("debit", "Credit card payment", "Credit card payment"),
    ("debit", "FD BOOKING 00462", "Fixed deposit"),
    ("debit", "SIP instalment", "Mutual fund purchase"),
    ("debit", "HOME INSURANCE PREMIUM", "Insurance"),
    ("debit", "SELF TRANSFER", "Internal transfer"),
    ("credit", "NEFT / SALARY CREDIT / EXAMPLE", "Salary"),
    ("credit", "SALARY", "Salary"),
    ("credit", "Savings bank interest", "Interest received"),
    ("credit", "Loan Disbursement #773", "Loan disbursement"),
    ("credit", "Income Tax Refund", "Tax refund"),
    ("credit", "ATM REVERSAL", "Reversal"),
    ("credit", "Travel reimbursement", "Reimbursement"),
    ("credit", "Transfer from self", "Internal transfer"),
    ("credit", "Split bill", "Shared expenses"),
    ("credit", "UPI/REF/000123456789/CR", None),
    ("credit", "UPI/CR/000123456789/Salary Credit/ABCD/abc", None),
    ("credit", "NEFT INWARD PAYMENT", None),
    ("credit", "No salary credited", None),
    ("credit", "Refund requested", None),
    ("credit", "salary credited and cash deposit", None),
    ("debit", "Loan disbursed", None),
    ("debit", "AUTOPAY MANDATE", None),
    ("debit", "ATMOSPHERE SHOP", None),
])
def test_direction_aware_bank_narrations(side, text, expected):
    assert comparison(text, side).suggestions.get("bank") == expected


@pytest.mark.parametrize("code,label", [
    ("5411", "Groceries"), ("5912", "Pharmacy"), ("0742", "Pet care"),
    ("4121", "Transportation"), ("5812", "Dining"), ("6211", "Investment platform"),
    ("0000", None), ("5411.0", None), ("742", None),
])
def test_unfamiliar_provider_mcc(code, label):
    result = comparison("UPI/DR/000123456789", mcc=code, merchant="Fictional Outlet")
    assert result.suggestions.get("bank") == label
    if label:
        assert code in result.reasons["bank"] and not unknown_businesses(result)
    assert not comparison("UPI/CR/000123456789", "credit", mcc=code).suggestions


def test_conflicting_mcc_and_unconfirmed_text_are_not_facts():
    details = "UPI/DR/000123456789"
    result = comparison(details, merchant="Netflix", mcc="5411")
    assert not result.suggestions and not unknown_businesses(result)
    assert "disagree" in result.reasons["bank"]
    assert not comparison(details, merchant="Netflix", notes="not a loan repayment").suggestions
    assert not comparison(details, mcc="5411", notes="loan emi and rent payment").suggestions
    assert not comparison(details, description="Paid to Loan Repayment").suggestions
    assert comparison(details, notes="School fees").suggestions["bank"] == "Education"
    assert comparison(details, notes="School fees", provider_tag="Learning").suggestions["bank"] == "Learning"


def test_all_catalog_entries_round_trip():
    for code, label in MCC.items():
        assert transaction_hint(dict(debit=1, details=""), {"mcc": code}, None)[0] == label
    for side, rules in PHRASES.items():
        for tokens, label in rules.items():
            row = dict(debit=side == "debit", details=" ".join(tokens))
            assert transaction_hint(row, {}, None)[0] == label, tokens


def test_unfamiliar_outlets_and_company_variants():
    assert merchant_category("\uff3a\uff25\uff30\uff34\uff2f STORE #123") == "Groceries"
    assert merchant_category("Sample Veterinary Clinic, LLC") == "Pet care"
    assert merchant_category("Fresh Town Supermarket LLP") == "Groceries"
    assert merchant_category("Uber unrelated store #1") is None


@pytest.mark.parametrize("tag", ["#\U0001f504 Miscellaneous", "MISC.", "Miscellanous", "Other", "Uncategorized"])
def test_generic_tag_allows_more_specific_evidence(tag):
    detail = "UPI/DR/000123456789"
    result = comparison(detail, description="Paid to RR BIKE RENTAL Central", provider_tag=tag)
    assert result.suggestions == {"bank": "Vehicle rental"}
    assert result.reasons["bank"] == "Merchant dictionary"
    assert result.combined(result.links["bank"][0])["provider_tag"] == tag
    assert comparison(detail, mcc="5411", provider_tag=tag).suggestions["bank"] == "Groceries"
    assert comparison(detail, notes="School fees", provider_tag=tag).suggestions["bank"] == "Education"
    unresolved = comparison(detail, merchant="Fictional Outlet", provider_tag=tag)
    assert not unresolved.suggestions and unknown_businesses(unresolved)
    assert not comparison(detail, "credit", merchant="Netflix", provider_tag=tag).suggestions
    assert comparison(detail, "credit", description="Refund from Shop", provider_tag=tag).suggestions["bank"] == "Refund"
