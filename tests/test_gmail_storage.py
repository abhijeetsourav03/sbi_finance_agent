"""Offline fixtures. Never read local credentials, settings or Gmail."""
from base64 import urlsafe_b64encode
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.gmail_storage import gmail_directory, migrate


def fixture_files(root):
    folder = root / "data/raw_statements"
    folder.mkdir(parents=True)
    manifest = root / "data/manifest.json"
    (folder / "manual.xlsx").write_bytes(b"manual")
    rows = []
    for filename in ("a.pdf", "b.xlsx"):
        source = folder / filename
        source.write_bytes(b"test")
        rows.append(dict(saved_path=str(source), size_bytes=4, attachment_key=filename))
    manifest.write_text(json.dumps({"downloaded": rows}))
    return folder, manifest


def test_migration(tmp_path):
    folder, manifest = fixture_files(tmp_path)
    destination = gmail_directory(tmp_path)
    assert gmail_directory(tmp_path, "data/raw_statements") == destination
    assert gmail_directory(tmp_path, "custom") == tmp_path / "custom"
    assert migrate(tmp_path) == 2
    assert migrate(tmp_path) == 0
    assert list(folder.iterdir()) == [folder / "manual.xlsx"]
    for row in json.loads(manifest.read_text())["downloaded"]:
        path = Path(row["saved_path"])
        assert path == destination / row["attachment_key"]
        assert path.read_bytes() == b"test"


@pytest.mark.parametrize("failure", ["collision", "mismatch", "commit"])
def test_migration_preserves_old_files_on_failure(tmp_path, failure, monkeypatch):
    folder, manifest = fixture_files(tmp_path)
    original = manifest.read_bytes()
    target = gmail_directory(tmp_path)
    if failure == "collision":
        target.mkdir(parents=True)
        (target / "b.xlsx").write_bytes(b"existing")
    elif failure == "mismatch":
        (folder / "b.xlsx").write_bytes(b"changed")
    else:
        def fail(*args):
            raise OSError("simulated manifest write error")
        monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises((OSError, ValueError)):
        migrate(tmp_path)
    assert manifest.read_bytes() == original
    assert not (target / "a.pdf").exists()
    assert len(list(folder.iterdir())) == 3
    if failure == "collision":
        assert (target / "b.xlsx").read_bytes() == b"existing"


def test_mock_gmail_fetch(tmp_path, monkeypatch):
    with patch("dotenv.load_dotenv"):
        from src import gmail_client
    directory = gmail_directory(tmp_path)
    monkeypatch.setattr(gmail_client, "STATEMENTS_DIR", directory)
    service = MagicMock()
    parts = [{"filename": "sample.xlsx", "partId": str(n),
              "body": {"data": urlsafe_b64encode(bytes([n])).decode()}} for n in range(3)]
    service.users().messages().get().execute.return_value = {"payload": {"parts": parts}}
    manifest = {"downloaded": []}
    fetch = gmail_client.download_attachments_for_message
    assert fetch(service, "synthetic", manifest) == 3
    assert fetch(service, "synthetic", manifest) == 0
    paths = [Path(row["saved_path"]) for row in manifest["downloaded"]]
    assert all(path.parent == directory for path in paths)
    assert [path.read_bytes() for path in paths] == [bytes([n]) for n in range(3)]
