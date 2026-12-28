"""Readers for the observed Google Pay activity HTML and Navi statement PDF."""
from datetime import datetime
from html.parser import HTMLParser
import re

from .formats import FormatError, PDF_LOCK, bounded, pdf_tables


class ActivityParser(HTMLParser):
    """Read only content cells in each activity card. Never render HTML."""
    def __init__(self):
        super().__init__()
        self.cards = []
        self.stack = []
        self.card = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "div":
            self.stack.append((self.card, self.cell))
            classes = (dict(attrs).get("class") or "").split()
            if "outer-cell" in classes:
                self.card = {}
                self.cards.append(self.card)
            elif self.card is not None and "content-cell" in classes and "mdl-typography--text-right" not in classes:
                side = "details" if "mdl-typography--caption" in classes else "event"
                if side in self.card:
                    raise FormatError("Repeated Google activity cell. Review the export format.")
                self.cell = self.card[side] = [""]
        if tag == "br" and self.cell is not None:
            self.cell.append("")

    def handle_endtag(self, tag):
        if tag == "div" and self.stack:
            self.card, self.cell = self.stack.pop()

    def handle_data(self, data):
        if self.cell is not None:
            self.cell[-1] += data


def google_activity(data: bytes) -> dict:
    parser = ActivityParser()
    parser.feed(data.decode("utf-8-sig"))
    parser.close()
    if not parser.cards or parser.stack:
        raise FormatError("Expected a complete Google Pay My Activity HTML export.")
    rows = [["Event", "Timestamp", "Product details"]]
    for card in parser.cards:
        event, details = card.get("event", []), card.get("details", [])
        if len(event) < 2 or "Google Pay" not in [v.strip() for v in details]:
            raise FormatError("Unrecognized or mixed Google activity export.")
        rows.append([event[0].strip(), event[1].strip(), "\n".join(details)])
    return {"Google Pay activity": bounded(rows)}


def navi_pdf(data: bytes) -> dict:
    import pymupdf

    rows = [["Date", "Time", "Transaction Details", "Account", "Amount", "PDF page"]]
    with PDF_LOCK, pymupdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass or len(doc) > 100:
            raise FormatError("Use an unlocked PDF of at most 100 pages.")
        for page in doc:
            lines = [(line["bbox"][0], line["bbox"][1],
                      "".join(s["text"] for s in line["spans"]).strip())
                     for block in page.get_text("dict")["blocks"]
                     for line in block.get("lines", [])]
            headers = ["Date", "Transaction details", "Account", "Amount"]
            starts = [i for i in range(len(lines)-3) if [v[2] for v in lines[i:i+4]] == headers]
            if page.number == 0 and not starts:
                break
            if len(starts) != 1:
                raise FormatError(f"Missing Navi column headings on page {page.number+1}.")
            start = starts[0]
            x = [v[0] for v in lines[start:start+4]]
            body = [(a,b,c) for a,b,c in lines[start+4:] if c]
            dates = [y for a,y,v in body if abs(a-x[0]) < 5 and re.fullmatch(r"\d{1,2} [A-Za-z]{3} \d{4}",v)]
            if not dates or dates != sorted(set(dates)) or any(y < dates[0]-3 for _,y,_ in body):
                raise FormatError(f"Unexpected Navi row layout on page {page.number+1}.")
            for top, bottom in zip(dates, dates[1:]+[float("inf")]):
                cols = [[], [], [], []]
                for a,y,v in body:
                    if top-3 <= y < bottom-3:
                        col = sum(a >= boundary-8 for boundary in x[1:])
                        cols[col].append(v)
                if len(cols[0]) != 2 or len(cols[3]) != 1 or not cols[1]:
                    raise FormatError(f"Unrecognized Navi transaction on page {page.number+1}.")
                rows.append([*cols[0], "\n".join(cols[1]), "\n".join(cols[2]), cols[3][0], str(page.number+1)])
        else:
            return {"Navi payments": bounded(rows)}
    return pdf_tables(data)


def timestamp(value: str, patterns: list[str]) -> str:
    """Reject unknown date conventions rather than changing the source day."""
    value = " ".join(value.split())
    for fmt in patterns:
        try:
            return datetime.strptime(value, fmt).isoformat()
        except ValueError:
            continue
    raise ValueError("Unrecognized date or time.")
