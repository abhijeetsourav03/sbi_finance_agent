"""Run explicitly against loopback Ollama. Generates only synthetic local artifacts."""
import json
import os
from pathlib import Path
from tempfile import mkdtemp

from src.statement_manager.storage import Archive
from src.statement_manager.workflow import approve, propose, history
from src.statement_manager.processed import _decode
from src.statement_manager.extraction import extract

CASES = [
    ("SBI", "Account overview\nPosting day,Money out,Money in,Running funds\n"
     "21/04/2026,12.25,,87.75\n22/04/2026,,5.05,92.80\n"),
    ("BHIM", "Settlement day,Signed INR movement,Recipient label,Trace code\n"
     "2026-04-21,-12.25,Shop,000123\n2026-04-22,+5.05,Friend,000124\n"),
]
TOTALS = "Transaction count,2\nTotal debit,12.25\nTotal credit,5.05\n"


def run():
    base = Path("data/adaptive_demo")
    base.mkdir(parents=True, exist_ok=True)
    root = Path(mkdtemp(dir=base))
    store = Archive(root, "synthetic")
    model = os.getenv("STATEMENT_MODEL","qwen2.5-coder:3b")
    print("Synthetic workspace", root, flush=True)
    results = []
    for provider, source in CASES:
        for month in (4,5):
            text = source.replace("/04/",f"/{month:02}/").replace("-04-",f"-{month:02}-")+TOTALS
            digest,_ = store.receive(provider,"test",f"{provider}-{month}.csv",text.encode())
            try:
                trial = propose(store,digest,model=model,allow_ai=month==4)
                if trial is None:
                    raise ValueError("No matching template")
                plan,result,metrics = trial
            except ValueError:
                print(provider, "Rejected proposal", history(store,digest)[0]["metrics"],flush=True)
                break
            print(provider, plan.model_dump_json(), metrics, result.stats(), flush=True)
            expected = [(f"2026-{month:02}-21","debit",1225),(f"2026-{month:02}-22","credit",505)]
            actual = [(r.transaction_date.isoformat(),r.direction,r.amount_paise) for r in result.records]
            correct = sum(a==b for a,b in zip(expected,actual))
            print("Exact date, direction and paise",correct,"/ 2", flush=True)
            if month==4 and provider=="BHIM" and (result.errors or actual!=expected or
                    plan.document_type!="upi_statement" or "counterparty" not in plan.tables[0].columns):
                print("Scripted fixture reviewer corrects sign, role and type. No model retry.", flush=True)
                plan.document_type="upi_statement"
                plan.tables[0].direction="positive_credit"
                plan.tables[0].columns=["date","amount","counterparty","bank_reference"]
                plan.ambiguities=[]
                result=extract(store.item(digest),store.inspect(digest),plan)
                actual=[(r.transaction_date.isoformat(),r.direction,r.amount_paise) for r in result.records]
            if result.errors or actual!=expected or result.totals!={"debit":1225,"credit":505}:
                break
            if provider=="BHIM":
                assert [(r.counterparty,r.bank_reference) for r in result.records]==[("Shop","000123"),("Friend","000124")]
            path = approve(store,digest,plan)
            assert _decode(path.read_bytes(),store.item(digest))==store.records(digest)
            assert month==4 or (metrics["calls"]==0 and metrics["reused"])
            print("Verified workbook",path.name,flush=True)
            results.append([provider,month,metrics])
    print(json.dumps(results))
    if not any(m==5 for _,m,_ in results):
        raise SystemExit("No live reuse verified.")


def run_orbit():
    """Unseen provider, unequal signed totals, no manual field overrides."""
    from uuid import uuid4
    root = Path("data/adaptive_demo") / ("orbit-" + uuid4().hex[:8])
    root.mkdir(parents=True)
    store = Archive(root, "synthetic")
    model = os.getenv("STATEMENT_MODEL", "qwen2.5-coder:3b")
    print(root, flush=True)
    for month, debit, credit, ref1, ref2 in [
        ("03", "38.40", "11.05", "001122334455", "005566778899"),
        ("04", "42.07", "14.02", "003344556677", "007788990011"),
    ]:
        text = ("Orbit UPI statement\nBooked on,Account delta INR,Transfer reference\n"
                f"2026-{month}-24,-{debit},{ref1}\n2026-{month}-25,+{credit},{ref2}\n"
                f"Transaction count,2\nTotal debit,{debit}\nTotal credit,{credit}\n")
        digest, new = store.receive("Other", "demo", f"orbit-{month}.csv", text.encode())
        first = month == "03"
        assert new
        proposal = propose(store, digest, model=model, allow_ai=first)
        assert proposal
        plan, result, usage = proposal
        print(plan.model_dump_json(), usage, result.stats(), flush=True)
        assert usage["calls"] == int(first) and usage["reused"] == (not first)
        assert plan.provider == "Orbit" and plan.document_type == "upi_statement"
        assert result.complete
        rows = [(r.transaction_date.isoformat(), r.direction, r.amount_paise,
                 r.bank_reference or r.upi_reference) for r in result.records]
        assert rows == [(f"2026-{month}-24", "debit", int(debit.replace(".", "")), ref1),
                        (f"2026-{month}-25", "credit", int(credit.replace(".", "")), ref2)]
        path = approve(store, digest, plan)
        assert _decode(path.read_bytes(), store.item(digest)) == store.records(digest)
        print("Verified", path, flush=True)


if __name__ == "__main__":
    run()
