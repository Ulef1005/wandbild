"""docs/openapi.json: the OpenAPI file of the served routes, published with the docs (ADR 0011).

`python -m wandbild.openapi` writes it; a test fails when the committed file differs from what the app serves.
"""
import json
import sys
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "docs" / "openapi.json"


def render() -> str:
    from .app import app
    return json.dumps(app.openapi(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main() -> int:
    temporary = FILE.with_suffix(".json.tmp")
    temporary.write_text(render(), encoding="utf-8")
    temporary.replace(FILE)  # a killed run never leaves a truncated file
    print(f"wrote {FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
