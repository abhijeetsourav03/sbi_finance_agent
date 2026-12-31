"""Read-only SBI narration fields. Never supply matching or category decisions."""
import re

# Labels and explanations are shared across the review screen and export.
COLUMNS = {
    "sbi_party": ("SBI party text", "Name fragment in the SBI narration. It may be abbreviated."),
    "sbi_number": ("SBI narration reference", "Reference printed inside the narration. Filter this column to compare rows sharing it."),
    "sbi_posting": ("SBI posting", "The opening posting code, preserved as printed."),
    "sbi_meaning": ("SBI posting meaning", "Explanation of known posting abbreviations. Financial direction comes from SBI amounts."),
    "sbi_channel": ("SBI channel", "Payment channel identified by the statement prefix."),
    "sbi_operation": ("SBI operation", "Raw operation in the SBI narration. REF alone does not establish a refund."),
    "sbi_operation_meaning": ("SBI operation meaning", "DR means debit and CR means credit. Unverified codes remain unresolved."),
    "sbi_bank": ("SBI bank code", "Institution code in the narration. It may identify a payment intermediary."),
    "sbi_institution": ("SBI bank name", "Name associated with a recognized bank code. Other codes stay untranslated."),
    "sbi_ifsc": ("SBI narration IFSC", "Indian Financial System Code printed in a supported NEFT entry."),
    "sbi_address": ("SBI UPI address text", "Address fragment as printed. Missing VPA characters cannot be recovered from this text."),
    "sbi_remarks": ("SBI remarks", "Possibly truncated payment remarks, separate from the UPI app notes."),
    "sbi_identifier": ("SBI trailing ID", "13 digits before AT in recognized transfers. Exact internal purpose unverified."),
    "sbi_branch_code": ("SBI branch code", "Five-digit code printed after AT. Leading zeroes are preserved."),
    "sbi_branch": ("SBI branch", "Branch text in the statement. It does not establish the payment location."),
    "sbi_unparsed": ("SBI remaining text", "Unrecognized or incomplete fields preserved for inspection."),
}

POSTINGS = {
    "WDL TFR": "Withdrawal by transfer", "DEP TFR": "Deposit by transfer",
    "ATM WDL": "ATM withdrawal", "CEMTEX DEP": "Deposit (CEMTEX unverified)",
    "DEBIT": "Debit", "CR": "Credit",
}
CHANNELS = {
    "UPI": "Unified Payments Interface", "IMPS": "Immediate Payment Service",
    "NEFT": "National Electronic Funds Transfer", "ATM": "Automated Teller Machine",
    "CBDC": "Central Bank Digital Currency",
}
BANKS = {
    "YESB": "Yes Bank", "SBIN": "State Bank of India", "UTIB": "Axis Bank",
    "HDFC": "HDFC Bank", "AIRP": "Airtel Payments Bank", "BARB": "Bank of Baroda",
    "KKBK": "Kotak Mahindra Bank", "ICIC": "ICICI Bank", "BKID": "Bank of India",
    "CNRB": "Canara Bank", "FDRL": "Federal Bank", "INDB": "IndusInd Bank",
    "PUNB": "Punjab National Bank", "UBIN": "Union Bank of India", "IDIB": "Indian Bank",
    "IOBA": "Indian Overseas Bank", "IDFB": "IDFC FIRST Bank", "RATN": "RBL Bank",
    "AUBL": "AU Small Finance Bank",
}


def parse(details):
    fields = dict.fromkeys(COLUMNS)
    # Rejoin a numeric ID only where a line break splits the expected 13 digits.
    text = re.sub(r"(?<!\d)(\d{9})[ \t]*[\r\n]+\s*(\d{4})(?=\s+AT\s)", r"\1\2", details)
    # CBDC entries can wrap the same trailing identifier after three digits.
    if re.match(r"^(?:WDL|DEP)\s+TFR\s+CBDC\s", text.strip()):
        text = re.sub(r"(?<!\d)(\d{3})[ \t]*[\r\n]+\s*(\d{10})(?=\s+AT\s)", r"\1\2", text)
    # On wrapped transfers the last remark character appears on the next line.
    if re.match(r"^(?:WDL|DEP)\s+TFR\s+UPI/(?:DR|CR)/", text.strip()):
        text = re.sub(r"(?<=\S)[\r\n]+[ \t]*(\S)(?=\s+[0-9]{13}\s+AT\s)", r"\1", text)
    text = " ".join(text.split())
    branch = re.search(r"\s+AT\s+([0-9]{5})\s+(.+)$", text)
    if branch:
        fields["sbi_branch_code"], fields["sbi_branch"] = branch.groups()
        text = text[:branch.start()]
    for code, meaning in POSTINGS.items():
        if text == code or text.startswith(code+" "):
            fields.update(sbi_posting=code, sbi_meaning=meaning)
            text = text[len(code):].strip()
            break
    if branch and fields["sbi_posting"] in ("WDL TFR", "DEP TFR"):
        tail = re.search(r"\s+([0-9]{13})$", text)
        if tail:
            fields["sbi_identifier"] = tail[1]
            text = text[:tail.start()]

    if text.startswith("UPI/"):
        fields["sbi_channel"] = "UPI"
        parts = text.split("/", 6)
        operation = parts[1]
        fields["sbi_operation"] = operation or None
        fields["sbi_operation_meaning"] = {"DR": "Debit", "CR": "Credit"}.get(operation, "Unverified")
        if len(parts) >= 3 and re.fullmatch(r"[0-9]{12}", parts[2]):
            fields["sbi_number"] = parts[2]
            text = "/".join(parts[3:])
            if operation in ("DR", "CR"):
                if len(parts) >= 4:
                    fields["sbi_party"] = parts[3].strip() or None
                    text = "/".join(parts[4:])
                if len(parts) >= 5 and re.fullmatch("[A-Za-z]{4}", parts[4]):
                    fields["sbi_bank"] = parts[4].upper()
                    fields["sbi_address"] = parts[5].strip() or None if len(parts) > 5 else None
                    fields["sbi_remarks"] = parts[6].strip() or None if len(parts) > 6 else None
                    text = ""
            elif operation == "REF" and text in ("CR", "DR"):
                fields["sbi_operation"] = f"REF/{text}"
                fields["sbi_operation_meaning"] = ("Credit" if text == "CR" else "Debit") + " (REF unverified)"
                text = ""
    elif text.startswith("NEFT*"):
        fields["sbi_channel"] = "NEFT"
        match = re.fullmatch(r"NEFT\*([A-Za-z]{4}0[A-Za-z0-9]{6})\*([A-Za-z0-9]+)\*(.+)", text)
        if match:
            fields.update(sbi_ifsc=match[1], sbi_bank=match[1][:4].upper(),
                          sbi_number=match[2], sbi_party=match[3].split("*", 1)[0],
                          sbi_remarks=match[3].partition("*")[2] or None)
            text = ""
    elif text.startswith("IMPS/"):
        fields["sbi_channel"] = "IMPS"
        match = re.fullmatch(r"IMPS/([0-9]{12})/(.+)", text)
        if match:
            fields["sbi_number"], text = match.groups()
    elif fields["sbi_posting"] == "ATM WDL":
        fields["sbi_channel"] = "ATM"
    elif text == "CBDC" or text.startswith("CBDC "):
        fields["sbi_channel"] = "CBDC"
        match = re.fullmatch(r"CBDC (?:([A-Za-z0-9]+) )?(LOAD|REDM|REDEEM)", text)
        if match:
            text, operation = match.groups()
            fields["sbi_operation"] = operation
            fields["sbi_operation_meaning"] = (
                "Possible wallet load" if operation == "LOAD" else "Possible wallet redemption"
            )
    fields["sbi_institution"] = BANKS.get(fields["sbi_bank"])
    fields["sbi_unparsed"] = text or None
    return fields


def review_hint(fields, *, debit):
    """Explain channel clues without assigning a category or changing the ledger."""
    channel = fields["sbi_channel"]
    operation = fields["sbi_operation"] or ""
    if channel == "CBDC":
        intro = "CBDC means Central Bank Digital Currency. India's Digital Rupee (e\u20b9) is issued by the RBI. "
        if operation == "LOAD" and debit:
            clue = "LOAD and this debit suggest money moved from SBI into a Digital Rupee wallet."
        elif operation in ("REDM", "REDEEM") and not debit:
            clue = f"{operation} and this credit suggest money returned from a Digital Rupee wallet to SBI."
        else:
            return intro + "Check your wallet history to confirm the movement and its purpose."
        return (intro + clue + " If you confirm both accounts are yours, consider CBDC | Internal Transfer. "
                "This entry alone cannot establish wallet ownership or spending.")
    if channel == "UPI" and operation.startswith("REF"):
        return "REF alone does not confirm a refund or reversal. Check the original payment and app history."
    if channel == "ATM":
        return "A cash withdrawal does not identify what you spent the cash on."
    if channel in ("UPI", "IMPS", "NEFT"):
        return "Check the party and remarks against your records. SBI may shorten names and payment addresses."
    return "Check the original narration before choosing a category. You can leave uncertain rows unassigned."
