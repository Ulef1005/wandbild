"""The base token copy, design/tokens/tokens.css: whether it is still the vendored base, unchanged.

    python3 scripts/tokens_base.py check    the drift check (scripts/check.sh)

The copy is vendored from the design builder's neutral base (MIT, App Design Standard). Its header records the source's
SHA-256; the check hashes the copy below the header and warns when it no longer matches, so the copy is never edited by
hand. It warns on drift and never fails on it. Moving to a newer base is its own step with a frame comparison of every approved screen.
Standard library only."""
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COPY = ROOT / "design" / "tokens" / "tokens.css"


def split(text: str) -> tuple[str, str]:
    """The header comment and the copy below it (the source's bytes, unchanged)."""
    head, _, body = text.partition("*/")
    return head, body.lstrip("\n")


def check() -> int:
    head, body = split(COPY.read_text(encoding="utf-8"))
    pin = re.search(r"source SHA-256: ([0-9a-f]{64})", head)
    if not pin:
        print("WARNING: design/tokens/tokens.css has no source SHA-256 in its header")
        return 0
    if hashlib.sha256(body.encode("utf-8")).hexdigest() != pin[1]:
        print("WARNING: design/tokens/tokens.css differs from its vendored source; the copy is never edited")
        return 0
    print(f"Design token copy OK (source SHA-256 {pin[1][:12]})")
    return 0


if __name__ == "__main__":
    sys.exit({"check": check}[sys.argv[1]]())
