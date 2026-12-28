# Phase 2.1 architecture

`statement_manager.py` is a local Streamlit application. It delegates to `src/statement_manager/`.

* `formats.py` reads UTF-8 CSV, unlocked XLSX and simple text PDF tables. The reader boundary accepts bytes and returns named tables. Add a verified adapter to ADAPTERS by provider and extension after inspecting a redacted layout and writing regression fixtures. No external model receives uploaded data.
* `normalize.py` suggests explicit header aliases, validates the selected mapping and emits strict Pydantic observations. Unmapped details survive in the original file and source rows. XLSX numeric values come from the cell XML to avoid float rounding. Date cells use openpyxl's typed date interpretation.
* `storage.py` keeps a SQLite database for each trusted owner and immutable file copies under data/statement_manager. A provider directory contains hashed owner and profile folders, then the full SHA-256 digest and the original filename. The database uses the digest as its import key. Each file is archived once per owner, including across profiles. Failure to decode leaves the file available for review.
* At confirmation, the service checks the archived file hash and parses again. A SQLite transaction inserts original logical rows, normalized observations and file status together. Changes to the original are rejected. Filesystem writes and SQLite commits are separate operations. A complete orphan copy can be reused on retry if its checksum matches.
* The UI keeps the selected table in local session state. No shared financial data cache. SQLite and files are unencrypted. Separate owner labels isolate workspaces, without authenticating people sharing one computer. Use a dedicated OS account and loopback only.

The next stage must link observations to authoritative bank movements with reviewed evidence. Never aggregate all observations as settled payments.


## Gmail archive

Gmail downloads use a dedicated gmail subdirectory under data/statement_manager/banks/sbi and the existing data/manifest.json. This is separate from the hashed manual upload folders and owner databases. The fetcher and legacy Excel consumers use the same path resolver. Only the manual upload workflow creates Statement Manager observations.
