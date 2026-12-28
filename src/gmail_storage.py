"""Paths and one-time relocation of manifest-tracked Gmail attachments."""
import json
from pathlib import Path
from tempfile import NamedTemporaryFile


def gmail_directory(root: Path, configured: str | None = None) -> Path:
    """Redirect the legacy .env default, retaining deliberate custom locations."""
    legacy = root / "data/raw_statements"
    if configured and (root / configured).resolve() != legacy.resolve():
        return root / configured
    return root / "data/statement_manager/banks/sbi/gmail"


def migrate(root: Path) -> int:
    """Move only known files on the same volume, without opening statement contents."""
    root = root.resolve()
    old = root / "data/raw_statements"
    new = gmail_directory(root)
    manifest = root / "data/manifest.json"
    if any(path.resolve() != path for path in (old, new, manifest)):
        raise ValueError("Unexpected redirected storage path.")
    before = manifest.read_bytes()
    contents = json.loads(before)
    plan = {}
    for row in contents["downloaded"]:
        source = root / row["saved_path"]
        if source.parent != old:
            continue
        target = new / source.name
        if source in plan or source.is_symlink() or not source.is_file():
            raise ValueError("Duplicate, redirected or missing source. No files moved.")
        if source.stat().st_size != row["size_bytes"]:
            raise ValueError("Size mismatch. No files moved.")
        if target.exists() or target.is_symlink():
            raise FileExistsError("Destination already occupied. No files moved.")
        plan[source] = target
        row["saved_path"] = str(target)
    if not plan:
        return 0

    new.mkdir(parents=True, exist_ok=True)
    linked = []
    temporary = None
    try:
        with NamedTemporaryFile(dir=manifest.parent, delete=False, mode="w", encoding="utf-8") as out:
            temporary = Path(out.name)
            json.dump(contents, out, indent=2)
        # Exclusive hard links preserve file identity and keep originals until commit.
        for source, target in plan.items():
            target.hardlink_to(source)
            linked.append(target)
            if not target.samefile(source):
                raise RuntimeError("File identity check failed.")
        if manifest.read_bytes() != before:
            raise RuntimeError("Manifest changed during migration.")
        temporary.replace(manifest)
    except Exception:
        for target in linked:
            target.unlink()
        raise
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

    for source, target in plan.items():
        if not source.samefile(target):
            raise RuntimeError("Source changed. Both paths retained.")
        source.unlink()
    return len(plan)


if __name__ == "__main__":
    print(f"Moved {migrate(Path(__file__).resolve().parents[1])} Gmail attachments.")
