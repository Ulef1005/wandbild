"""The two design skills: wandbild-design (brand and admin app) and wandbild-tv (the TV screens). They point at the
approved files in design/ and keep no copy of them, so they cannot drift from what the app and the TV show."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".claude" / "skills" / "wandbild-design"
TV = ROOT / ".claude" / "skills" / "wandbild-tv"


def test_the_skill_has_its_frontmatter_and_success_comes_first():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert re.match(r"---\nname: wandbild-design\ndescription: .+\n", text)
    body = text.split("---", 2)[2]
    first = re.search(r"^## (.+)$", body, re.M)
    assert first and "SUCCESS" in first[1]
    assert "not `toni-design`" in text and "design/tokens/tokens.css" in text and "quotes his written approval" in text


def test_the_skill_keeps_no_copy_and_records_no_exception():
    assert [p.relative_to(SKILL).as_posix() for p in SKILL.rglob("*") if p.is_file()] == ["SKILL.md"]
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8").lower()
    assert "exception:" not in text and "except for" not in text
    assert not re.search(r"#[0-9a-f]{6}\b", text), "colour values belong in design/tokens, not in the skill"


def test_every_repository_path_the_skill_names_exists():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    named = set(re.findall(r"(?<![\w/])((?:design|web|tests|scripts|docs)/[\w./-]*[\w/])", text))
    assert {"design/BRAND.md", "design/DESIGN-CHECK.md", "design/screens/",
            "design/sources/check.cjs", "design/tokens/tokens.css"} <= named
    for path in named:
        assert (ROOT / path).exists(), path


def test_the_tv_skill_has_success_first_keeps_no_copy_and_names_real_paths():
    text = (TV / "SKILL.md").read_text(encoding="utf-8")
    assert re.match(r"---\nname: wandbild-tv\ndescription: .+\n", text)
    first = re.search(r"^## (.+)$", text.split("---", 2)[2], re.M)
    assert first and "SUCCESS" in first[1]
    assert [p.relative_to(TV).as_posix() for p in TV.rglob("*") if p.is_file()] == ["SKILL.md"]
    assert "live TV" in text and not re.search(r"#[0-9a-f]{6}\b", text.lower())
    named = set(re.findall(r"(?<![\w/])((?:design|web|tests|scripts|docs)/[\w./-]*[\w/])", text))
    assert {"design/components/blocks.css", "design/sources/blocks/build.cjs"} <= named
    for path in named:
        assert (ROOT / path).exists(), path


def test_each_skill_points_at_the_other():
    assert "wandbild-tv" in (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert "wandbild-design" in (TV / "SKILL.md").read_text(encoding="utf-8")
