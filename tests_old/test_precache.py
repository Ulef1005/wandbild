from scripts.check_precache import check


def test_missing_file_is_flagged(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text('<script type="module" src="/app.js"></script>')
    (web / "app.js").write_text("import { html } from './vendor/missing.js';")
    (web / "sw.js").write_text("const PRECACHE = ['/', '/index.html', '/sw.js', '/app.js'];")
    assert check(tmp_path) == ["Missing from PRECACHE: /vendor/missing.js"]
