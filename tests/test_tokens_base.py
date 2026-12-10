"""The base token copy is checked against the source SHA-256 its header records (scripts/tokens_base.py)."""
import hashlib
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tokens_base", ROOT / "scripts" / "tokens_base.py")
BODY = ":root { --paper: #fff; }\n"


def load(monkeypatch, copy):
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "COPY", copy)
    return module


def write(path: Path, body: str, sha: str | None) -> Path:
    head = f"/* Vendored base\n   source SHA-256: {sha}\n*/\n\n" if sha else "/* Vendored base */\n\n"
    path.write_text(head + body, encoding="utf-8")
    return path


def test_the_copy_checks_green_and_an_edit_or_a_missing_pin_warns(tmp_path, monkeypatch, capsys):
    sha = hashlib.sha256(BODY.encode()).hexdigest()
    module = load(monkeypatch, write(tmp_path / "tokens.css", BODY, sha))
    assert module.check() == 0 and "OK" in capsys.readouterr().out
    module = load(monkeypatch, write(tmp_path / "tokens.css", BODY + "/* edit */\n", sha))
    assert module.check() == 0 and "differs" in capsys.readouterr().out
    module = load(monkeypatch, write(tmp_path / "tokens.css", BODY, None))
    assert module.check() == 0 and "no source SHA-256" in capsys.readouterr().out


def test_the_shipped_copy_matches_its_pin_and_names_no_private_commit(monkeypatch, capsys):
    text = (ROOT / "design" / "tokens" / "tokens.css").read_text(encoding="utf-8")
    assert "commit" not in text.partition("*/")[0]
    module = load(monkeypatch, ROOT / "design" / "tokens" / "tokens.css")
    assert module.check() == 0 and "OK" in capsys.readouterr().out
