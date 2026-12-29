"""Discover local drop folders without walking private managed archives."""
from pathlib import Path
import re

from .storage import PROVIDERS, Archive, identity


def candidates(archive: Archive, provider: str) -> list[Path]:
    # The original shared drop folders belong to the default local workspace only.
    if archive.owner != identity("local") or not PROVIDERS[provider].startswith("upi/"):
        return []
    folder = archive.root / PROVIDERS[provider]
    if folder.resolve() != folder:
        return []
    suffixes = {".csv", ".xlsx", ".pdf"}
    if provider == "Google Pay":
        suffixes.add(".html")
    paths = []
    for base, dirs, files in folder.walk():
        dirs[:] = [name for name in dirs if name.casefold() != "processed"
                   and not re.fullmatch("[0-9a-f]{24}", name)
                   and not name.startswith(".") and (base / name).resolve() == base / name]
        for name in files:
            path = base / name
            if (path.suffix.lower() in suffixes and not name.startswith((".", "~$"))
                    and path.resolve() == path and path.is_file()):
                paths.append(path.relative_to(folder))
    return sorted(paths)


def receive_local(archive: Archive, provider: str, profile: str, relative: Path):
    if relative not in candidates(archive, provider):
        raise ValueError("This file is no longer in the provider folder.")
    path = archive.root / PROVIDERS[provider] / relative
    if path.stat().st_size > 20 * 1024**2:
        raise ValueError("File exceeds 20 MB.")
    return archive.receive(provider, profile, relative.name, path.read_bytes())
