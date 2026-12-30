"""Per-owner document proposals, validation, approval and revision history."""
import json
from time import perf_counter

from .discovery import DocumentPlan, describe, discover
from .extraction import extract
from .processed import publish, _path, _decode, _encode
from hashlib import sha256


def log_run(db, digest, action, plan, stats, usage, version=None, workbook=None):
    db.execute("""INSERT INTO processing_runs(digest,action,version,plan,metrics,statistics,workbook)
        VALUES(?,?,?,?,?,?,?)""", (digest, action, version, json.dumps(plan), json.dumps(usage),
                                   json.dumps(stats), workbook))


def scope(archive, item, tables):
    return (*archive._scope(item), describe(tables)[1])


def memory(archive):
    with archive.connect() as db:
        return [dict(r) for r in db.execute("""SELECT * FROM document_schemas
            ORDER BY created DESC,version DESC""")]


def history(archive, digest):
    with archive.connect() as db:
        return [dict(r) for r in db.execute("""SELECT * FROM processing_runs WHERE digest=?
            ORDER BY id DESC""", (digest,))]


def checked_sign_alternative(item, tables, plan, result):
    """Only suggest the opposite sign convention with independent, conclusive evidence."""
    if (len(tables) != 1 or len(plan.tables) != 1 or len(result.errors) != 2
            or {key.rstrip("s") for key in result.mismatches} != {"total debit", "total credit"}
            or "transaction count" not in result.checks
            or not all(result.totals[k] for k in ("debit", "credit"))):
        return None
    opposite = {"positive_debit": "positive_credit", "positive_credit": "positive_debit"}
    direction = plan.tables[0].direction
    if direction not in opposite:
        return None
    alternate = plan.model_copy(deep=True)
    alternate.tables[0].direction = opposite[direction]
    checked = extract(item, tables, alternate)
    if checked.complete:
        return alternate, checked


def propose(archive, digest, *, model=None, clarification="", allow_ai=True):
    started = perf_counter()
    item = archive.item(digest)
    tables = archive.inspect(digest)
    description, signature = describe(tables)
    key = (*archive._scope(item), signature)
    usage = dict(calls=0, reused=False, interventions=int(bool(clarification)))
    with archive.connect() as db:
        previous = db.execute("""SELECT plan,version FROM document_schemas WHERE provider=? AND
              profile=? AND suffix=? AND signature=? AND approved=1 ORDER BY version DESC LIMIT 1""", key).fetchone()
    plan = None
    if previous and not clarification:
        try:
            saved = DocumentPlan.model_validate_json(previous["plan"])
            if not extract(item, tables, saved).errors:
                plan = saved
                usage["reused"] = True
        except ValueError:
            pass
    if plan is None and not allow_ai:
        return None
    try:
        if plan is None:
            plan = discover(item, description, model, usage, clarification)
        result = extract(item, tables, plan)
    except (ValueError, TypeError, KeyError, IndexError):
        usage["elapsed_ms"] = round((perf_counter()-started)*1000)
        with archive.connect() as db:
            log_run(db, digest, "review", None, dict(validation="failed", review=1), usage)
        raise ValueError("No safe extraction proposal. Check Ollama, clarify the columns or use manual mapping.") from None
    if not usage["reused"] and not clarification:
        alternative = checked_sign_alternative(item, tables, plan, result)
        if alternative:
            usage["original_direction"] = plan.tables[0].direction
            usage["original_validation"] = result.stats()
            plan, result = alternative
    usage["elapsed_ms"] = round((perf_counter()-started)*1000)
    with archive.connect() as db:
        log_run(db, digest, "review" if result.errors else "preview", plan.model_dump(),
                result.stats(), usage, previous["version"] if usage["reused"] else None)
    return plan, result, usage


def approve(archive, digest, plan, *, reprocess=False):
    """Re-read immutable bytes and transactionally replace only this document's active records."""
    plan = DocumentPlan.model_validate(plan)
    item = archive.item(digest)
    if ((plan.document_type=="bank_statement" and item["provider"] not in ("SBI","Other bank","Other"))
            or (plan.document_type=="upi_statement" and item["provider"] in ("SBI","Other bank"))):
        raise ValueError("Document type conflicts with selected provider.")
    if item["state"]=="Imported" and not reprocess:
        raise ValueError("Already imported. Use explicit reprocessing.")
    tables = archive.inspect(digest)
    key = scope(archive, item, tables)
    result = extract(item, tables, plan)
    stats = result.stats()
    with archive.connect() as db:
        prior = db.execute("""SELECT plan FROM processing_runs WHERE digest=? AND
                           action IN ('preview','review') ORDER BY id DESC LIMIT 1""",(digest,)).fetchone()
        changed = bool(prior and json.loads(prior["plan"]) != plan.model_dump())
        log_run(db, digest, "review" if result.errors else "approval", plan.model_dump(),
                stats, dict(interventions=1, calls=0, corrected=changed or reprocess))
    if result.errors:
        raise ValueError("Validation failed. No active observations changed.")
    records = result.records
    with archive.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("SELECT state,config FROM imports WHERE digest=?", (digest,)).fetchone()
        if tuple(current)!=(item["state"], item["config"]):
            raise ValueError("Another session changed this document. Refresh before approving.")
        previous = db.execute("""SELECT plan,version FROM document_schemas WHERE provider=? AND
              profile=? AND suffix=? AND signature=? ORDER BY version DESC LIMIT 1""", key).fetchone()
        version = previous["version"] if previous else 0
        if not previous or json.loads(previous["plan"]) != plan.model_dump():
            version += 1
            db.execute("""INSERT INTO document_schemas(provider,profile,suffix,signature,version,
                plan,approved_from,statistics) VALUES(?,?,?,?,?,?,?,?)""",
                (*key, version, plan.model_dump_json(), digest, json.dumps(stats)))
        else:
            db.execute("""UPDATE document_schemas SET last_used=CURRENT_TIMESTAMP,statistics=?
                WHERE provider=? AND profile=? AND suffix=? AND signature=? AND version=?""",
                (json.dumps(stats), *key, version))
        db.execute("DELETE FROM observations WHERE digest=?", (digest,))
        db.execute("DELETE FROM source_rows WHERE digest=?", (digest,))
        # Internal source keys are contiguous across sheets. Payload rows stay sheet-local.
        positions = {}
        for name, table in tables.items():
            for n, raw in enumerate(table, 1):
                pos = len(positions)+1
                positions[name,n] = pos
                db.execute("INSERT INTO source_rows VALUES(?,?,?)", (digest,pos,json.dumps(raw)))
        db.executemany("INSERT INTO observations VALUES(?,?,?,?,?,?,?)",
            ((r.observation_id,digest,positions[r.sheet,r.row_number],r.transaction_date.isoformat(),
              r.amount_paise,r.direction,r.model_dump_json()) for r in records))
        output = publish(db, archive, dict(item,kind="import"), [r.model_dump(mode="json") for r in records],
                         tables=tables, version=version, validation=stats["validation"])
        days = [r.transaction_date for r in records]
        db.execute("""UPDATE imports SET state='Imported',config=?,schema_info=?,errors=NULL,n=?,
                   first_day=?,last_day=? WHERE digest=?""",
                   (plan.model_dump_json(),json.dumps(dict(signature=key[-1],version=version)),
                    len(records),min(days).isoformat(),max(days).isoformat(),digest))
        log_run(db,digest,"reprocess" if reprocess else "import",plan.model_dump(),stats,
                dict(calls=0),version,output.name)
    return output


def workbook_bytes(archive, digest):
    item = archive.item(digest)
    if item["state"]!="Imported":
        raise ValueError("Import the validated statement first.")
    with archive.connect() as db:
        entry = db.execute("""SELECT * FROM processed_statements WHERE digest=? AND provider=?
            AND profile=? AND kind='import' ORDER BY version DESC LIMIT 1""",
            (digest,item["provider"],item["profile"])).fetchone()
    if entry is None:
        tables = archive.inspect(digest)
        with archive.connect() as db:
            dest = publish(db, archive, dict(item,kind="import"), archive.records(digest), tables=tables)
        return dest.read_bytes()
    data = _path(archive,item,entry["workbook"]).read_bytes()
    if sha256(data).hexdigest()!=entry["checksum"]:
        raise ValueError("Workbook checksum failed. Reprocess from the archived original.")
    if item["provider"] == "Paytm" and json.loads(item["config"]).get("adapter") == "provider-v1":
        rows = archive.records(digest)
        if any(r["provider_tag"] for r in rows) and _decode(data, item) != rows:
            # Regenerate the download only. Keep the previous local artifact.
            return _encode(rows, archive.inspect(digest))
    return data
