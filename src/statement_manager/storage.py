"""Per-owner local archive. Only successful whole-table imports create observations."""
from contextlib import contextmanager
from datetime import date, timedelta
from hashlib import sha256
import json
import ntpath
from pathlib import Path, PureWindowsPath
import sqlite3

from .formats import READERS, read_tables
from .normalize import normalize
from .providers import PAYTM, recognize, supplementary
from .pdf_layout import LayoutRequired
from .schema import fingerprint, names_for

ROOT = Path(__file__).resolve().parents[2] / "data" / "statement_manager"
PROVIDERS = {
    "SBI": "banks/sbi", "Other bank": "banks/other",
    "Google Pay": "upi/google_pay", "PhonePe": "upi/phonepe", "Paytm": "upi/paytm",
    "Navi": "upi/navi", "BHIM": "upi/bhim", "CRED": "upi/cred", "Other": "other",
}


def prepare(root: Path = ROOT) -> None:
    for location in PROVIDERS.values():
        (root / location).mkdir(exist_ok=True, parents=True)


def identity(label: str) -> str:
    if not label.strip() or len(label) > 80:
        raise ValueError("Use a nonempty local label of at most 80 characters.")
    return sha256(label.strip().encode()).hexdigest()


class Archive:
    def __init__(self, root: Path, owner: str):
        self.root = root.resolve()
        self.owner = identity(owner)
        prepare(self.root)
        self.database = self.root / (self.owner + ".sqlite3")
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS imports(
                    digest TEXT PRIMARY KEY, provider TEXT NOT NULL, profile TEXT NOT NULL,
                    filename TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP,
                    state TEXT DEFAULT 'Awaiting mapping', schema_info TEXT, config TEXT,
                    errors TEXT, n INTEGER DEFAULT 0, first_day TEXT, last_day TEXT);
                CREATE TABLE IF NOT EXISTS document_schemas(
                    provider TEXT, profile TEXT, suffix TEXT, signature TEXT, version INTEGER,
                    plan TEXT NOT NULL, approved_from TEXT REFERENCES imports(digest),
                    created TEXT DEFAULT CURRENT_TIMESTAMP, last_used TEXT DEFAULT CURRENT_TIMESTAMP,
                    statistics TEXT, approved INTEGER NOT NULL DEFAULT 1,
                    PRIMARY KEY(provider,profile,suffix,signature,version));
                CREATE TABLE IF NOT EXISTS processing_runs(
                    id INTEGER PRIMARY KEY, digest TEXT REFERENCES imports(digest),
                    created TEXT DEFAULT CURRENT_TIMESTAMP, action TEXT, version INTEGER,
                    plan TEXT, metrics TEXT, statistics TEXT, workbook TEXT);
                CREATE TABLE IF NOT EXISTS folder_tables(
                    digest TEXT NOT NULL, provider TEXT NOT NULL, version INTEGER NOT NULL,
                    filename TEXT NOT NULL, payload TEXT NOT NULL, checksum TEXT NOT NULL,
                    n INTEGER NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(digest,provider,version));
                CREATE TABLE IF NOT EXISTS processed_statements(
                    digest TEXT NOT NULL, provider TEXT NOT NULL, profile TEXT NOT NULL,
                    kind TEXT NOT NULL, version INTEGER NOT NULL, filename TEXT NOT NULL,
                    workbook TEXT NOT NULL, checksum TEXT NOT NULL, n INTEGER NOT NULL,
                    created TEXT DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(digest,provider,profile,kind,version));
                CREATE TABLE IF NOT EXISTS layouts(
                    provider TEXT NOT NULL, profile TEXT NOT NULL, suffix TEXT NOT NULL,
                    signature TEXT NOT NULL, version INTEGER NOT NULL, config TEXT NOT NULL,
                    approved_from TEXT NOT NULL REFERENCES imports(digest),
                    approved_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(provider,profile,suffix,signature,version));
                CREATE TABLE IF NOT EXISTS source_rows(
                    digest TEXT REFERENCES imports, row_number INTEGER, cells TEXT NOT NULL,
                    PRIMARY KEY(digest,row_number));
                CREATE TABLE IF NOT EXISTS category_events(
                    event INTEGER PRIMARY KEY, movement TEXT NOT NULL, category TEXT,
                    created TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE INDEX IF NOT EXISTS category_history ON category_events(movement, event);
                CREATE TABLE IF NOT EXISTS match_events(
                    event INTEGER PRIMARY KEY, scope TEXT NOT NULL,
                    bank_id TEXT NOT NULL, observation_id TEXT,
                    created TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE IF NOT EXISTS observations(
                    id TEXT PRIMARY KEY, digest TEXT REFERENCES imports, row_number INTEGER,
                    day TEXT NOT NULL, amount_paise INTEGER NOT NULL CHECK(amount_paise>0),
                    direction TEXT NOT NULL, payload TEXT NOT NULL,
                    FOREIGN KEY(digest,row_number) REFERENCES source_rows);
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.database, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db
        finally:
            db.close()

    def path(self, item: dict) -> Path:
        folder = self.root / PROVIDERS[item["provider"]] / self.owner[:24] / identity(item["profile"])[:24]
        path = folder / item["digest"] / item["filename"]
        if not path.resolve().is_relative_to(self.root) or path.resolve() != path:
            raise ValueError("Archive path must stay inside this workspace.")
        return path

    def receive(self, provider: str, profile: str, filename: str, data: bytes) -> tuple[str, bool]:
        name = PureWindowsPath(filename)
        reserved = ntpath.isreserved(filename) if hasattr(ntpath, "isreserved") else name.is_reserved()
        if (not filename or name.name != filename or reserved
                or any(c in '<>:"/\\|?*' or ord(c) < 32 for c in filename)
                or name.suffix.lower() not in READERS):
            raise ValueError("Use a plain statement filename without path components.")
        if not data or len(data) > 20 * 1024**2:
            raise ValueError("Select a nonempty file up to 20 MB.")
        digest = sha256(data).hexdigest()
        item = dict(provider=provider, profile=profile.strip(), filename=filename, digest=digest)
        path = self.path(item)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM imports WHERE digest=?", (digest,)).fetchone():
                return digest, False
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                if sha256(path.read_bytes()).hexdigest() != digest:
                    raise ValueError("Archive mismatch. Check the local copy.")
            else:
                with path.open("xb") as output:
                    output.write(data)
            db.execute("""INSERT INTO imports(digest,provider,profile,filename)
                          VALUES(:digest,:provider,:profile,:filename)""", item)
        return digest, True

    def decisions(self, scope):
        active = {}
        with self.connect() as db:
            for key, obs in db.execute(
                    "SELECT bank_id, observation_id FROM match_events WHERE scope=? ORDER BY event", (scope,)):
                if obs is None:
                    active.pop(key, None)
                else:
                    active[key] = obs
        return active

    def decide(self, scope, previous, key, obs):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if previous != self.decisions(scope):
                raise ValueError("Another session changed the matches. Refresh and check again.")
            db.execute("INSERT INTO match_events(scope,bank_id,observation_id) VALUES(?,?,?)",
                       (scope, key, obs))

    def history(self) -> list[dict]:
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM imports ORDER BY rowid DESC")]

    def item(self, digest: str) -> dict:
        with self.connect() as db:
            row = db.execute("SELECT * FROM imports WHERE digest=?", (digest,)).fetchone()
            if row is None:
                raise ValueError("Unknown file in this workspace.")
            return dict(row)

    def payment_plans(self, item):
        return {sig: layout["positions"] for sig, layout in self.layouts(item).items()
                if sig.startswith("payments-v1-")}

    def inspect(self, digest: str, *, ask_pdf=False, proposal=None) -> dict:
        item = self.item(digest)
        try:
            data = self.path(item).read_bytes()
            if sha256(data).hexdigest() != digest:
                raise ValueError("Archive checksum mismatch.")
            plans = self.payment_plans(item) if item["filename"].lower().endswith(".pdf") else {}
            if proposal is not None:
                plans[proposal.signature] = proposal.mapping
            tables = read_tables(item["provider"], item["filename"], data, plans=plans, ask_pdf=ask_pdf)
            export = recognize(item["provider"], Path(item["filename"]).suffix.lower(), tables)
        except (OSError, ValueError) as exc:
            message = "Cannot open archived file." if isinstance(exc, OSError) else str(exc)
            state = "Needs layout approval" if isinstance(exc, LayoutRequired) else "Read error"
            with self.connect() as db:
                db.execute("""UPDATE imports SET state=?,errors=?
                              WHERE digest=? AND state!='Imported'""", (state, message, digest))
            if isinstance(exc, LayoutRequired):
                raise
            raise ValueError(message) from None
        with self.connect() as db:
            state = "Ready for review" if export else "Awaiting mapping"
            if getattr(tables, "learned", False):
                state = "Needs layout approval"
            if any(supplementary(item["provider"], t) for t in tables.values()):
                state = "Supporting file"
            db.execute("""UPDATE imports SET schema_info=?,state=?,errors=NULL
                          WHERE digest=? AND state IN ('Awaiting mapping','Read error','Needs layout approval')""",
                       (json.dumps({k: v[0] if v else [] for k, v in tables.items()}), state, digest))
        return tables

    def preview(self, digest: str, tables: dict, config: dict):
        item = self.item(digest)
        source = {k: item[k] for k in ("provider", "profile", "filename")}
        sheet = config["sheet"]
        if config.get("adapter"):
            export = recognize(item["provider"], Path(item["filename"]).suffix.lower(), tables)
            if not export or export.sheet != sheet or config != export.config():
                raise ValueError("Statement layout changed. Review the file again.")
            return export.preview(dict(source, sha256=digest, sheet=sheet))
        if supplementary(item["provider"], tables[sheet]):
            raise ValueError("Supporting file without explicit payment direction.")
        return normalize(tables[sheet], config["header"], config["mapping"],
                         config["unit"], config["order"], dict(source, sha256=digest, sheet=sheet))

    @staticmethod
    def _scope(item: dict) -> tuple[str, str, str]:
        return item["provider"], item["profile"], Path(item["filename"]).suffix.lower()

    def layouts(self, item: dict) -> dict:
        """Return the newest explicit approval for each layout in this payment profile."""
        with self.connect() as db:
            rows = db.execute("""SELECT signature,version,config FROM layouts
                WHERE provider=? AND profile=? AND suffix=? ORDER BY version""", self._scope(item))
            return {r["signature"]: dict(json.loads(r["config"]), version=r["version"]) for r in rows}

    def _remember(self, db, item: dict, headers: list[str], config: dict) -> None:
        signature = fingerprint(headers)
        if signature is None:
            raise ValueError("A reusable layout needs distinct, nonempty headers.")
        names = names_for(headers)
        template = json.dumps({
            "mapping": {k: names[i] for k, i in config["mapping"].items()},
            "unit": config["unit"], "order": config["order"],
        }, sort_keys=True)
        scope = (*self._scope(item), signature)
        previous = db.execute("""SELECT version,config FROM layouts WHERE provider=?
            AND profile=? AND suffix=? AND signature=? ORDER BY version DESC LIMIT 1""", scope).fetchone()
        if previous and previous["config"] == template:
            return
        version = previous["version"] + 1 if previous else 1
        db.execute("""INSERT INTO layouts(provider,profile,suffix,signature,version,config,approved_from)
                      VALUES(?,?,?,?,?,?,?)""", (*scope, version, template, item["digest"]))

    def save(self, digest: str, config: dict, *, remember: bool = False, proposal=None) -> int:
        if self.item(digest)["state"] == "Imported":
            return 0
        tables = self.inspect(digest, proposal=proposal)
        rows = tables[config["sheet"]]
        records, errors = self.preview(digest, tables, config)
        if not records and not errors:
            raise ValueError("No directional records. Original retained.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT state FROM imports WHERE digest=?", (digest,)).fetchone()[0] == "Imported":
                return 0
            db.execute("UPDATE imports SET config=?,schema_info=? WHERE digest=?",
                       (json.dumps(config), json.dumps({config["sheet"]: rows[config["header"]]}), digest))
            if errors:
                db.execute("UPDATE imports SET state='Validation failed',errors=? WHERE digest=?",
                           (json.dumps(errors), digest))
                return 0
            if proposal is not None:
                item = db.execute("SELECT * FROM imports WHERE digest=?", (digest,)).fetchone()
                db.execute("""INSERT OR IGNORE INTO layouts
                           (provider,profile,suffix,signature,version,config,approved_from)
                           VALUES(?,?,?,?,1,?,?)""",
                           (*self._scope(item), tables.signature, json.dumps({"positions": tables.mapping}), digest))
            if remember:
                item = db.execute("SELECT * FROM imports WHERE digest=?", (digest,)).fetchone()
                self._remember(db, dict(item), rows[config["header"]], config)
            db.executemany("INSERT INTO source_rows VALUES(?,?,?)",
                           ((digest, n, json.dumps(row)) for n, row in enumerate(rows, 1)))
            db.executemany("INSERT INTO observations VALUES(?,?,?,?,?,?,?)",
                           ((r.observation_id, digest, r.row_number, r.transaction_date.isoformat(),
                             r.amount_paise, r.direction, r.model_dump_json()) for r in records))
            item = dict(db.execute("SELECT * FROM imports WHERE digest=?", (digest,)).fetchone())
            from .processed import publish
            from .workflow import log_run
            version = 1
            if not config.get("adapter"):
                saved = db.execute("""SELECT version,config FROM layouts WHERE provider=? AND profile=?
                     AND suffix=? AND signature=? ORDER BY version DESC LIMIT 1""",
                     (*self._scope(item),fingerprint(rows[config["header"]]))).fetchone()
                if saved:
                    names = names_for(rows[config["header"]])
                    mapping = {k:names[i] for k,i in config["mapping"].items()}
                    if json.loads(saved["config"])==dict(mapping=mapping,order=config["order"],unit=config["unit"]):
                        version = saved["version"]
            output = publish(db, self, dict(item, kind="import"),
                             [r.model_dump(mode="json") for r in records], tables=tables, version=version)
            log_run(db, digest, "import", config, dict(count=len(records), validation="limited",
                    review=len(config.get("review", {}))), {}, version, output.name)
            days = [r.transaction_date for r in records]
            db.execute("""UPDATE imports SET state='Imported',errors=NULL,n=?,first_day=?,last_day=?
                          WHERE digest=?""", (len(records), min(days).isoformat(), max(days).isoformat(), digest))
        return len(records)

    def held(self, digest: str) -> list[dict]:
        item = self.item(digest)
        config = json.loads(item["config"] or "{}")
        reasons = config.get("review", {})
        if not reasons:
            return []
        with self.connect() as db:
            return [{"Row": n, "Reason": reasons[str(n)], "Source": " | ".join(json.loads(cells))}
                    for n, cells in db.execute("SELECT row_number,cells FROM source_rows WHERE digest=? ORDER BY row_number",
                                               (digest,)) if str(n) in reasons]

    def source_cells(self, observation_id):
        """Resolve the stored row key, including across adaptive multi-sheet imports."""
        with self.connect() as db:
            row = db.execute("""SELECT s.cells FROM observations o JOIN source_rows s
                ON o.digest=s.digest AND o.row_number=s.row_number WHERE o.id=?""",
                (observation_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def records(self, digest: str) -> list[dict]:
        with self.connect() as db:
            rows = [json.loads(r[0]) for r in db.execute(
                "SELECT payload FROM observations WHERE digest=? ORDER BY row_number", (digest,))]
            # Old provider-v1 imports stored Tags only in the original row cells.
            if rows and rows[0]["provider"] == "Paytm" and "provider_tag" not in rows[0]:
                config = json.loads(db.execute("SELECT config FROM imports WHERE digest=?", (digest,)).fetchone()[0])
                if config.get("adapter") == "provider-v1":
                    raw = {n: json.loads(cells) for n, cells in db.execute(
                        "SELECT row_number,cells FROM source_rows WHERE digest=?", (digest,))}
                    if [v.strip() for v in raw.get(config["header"]+1, [])] == PAYTM:
                        for row in rows:
                            cells = raw.get(row["row_number"], [])
                            if len(cells) == len(PAYTM):
                                row["provider_tag"] = cells[PAYTM.index("Tags")].strip() or None
            for row in rows:
                row.setdefault("provider_tag", None)
            return rows


def coverage(history: list[dict]) -> list[dict]:
    """Compare observed spans within each provider/profile, including nested intervals."""
    ends = {}
    result = []
    for row in sorted((r for r in history if r["state"] == "Imported"), key=lambda r: r["first_day"]):
        key = row["provider"], row["profile"]
        start, end = map(date.fromisoformat, (row["first_day"], row["last_day"]))
        previous = ends.get(key)
        note = "First observed span"
        if previous:
            if start <= previous:
                note = f"Overlap {start} to {min(previous, end)}"
            elif (start - previous).days > 1:
                note = f"Possible gap {previous + timedelta(days=1)} to {start - timedelta(days=1)}"
            else:
                note = "Adjacent"
        ends[key] = max(previous, end) if previous else end
        result.append(dict(provider=key[0], profile=key[1], filename=row["filename"],
                           first=start, last=end, coverage=note))
    return result
