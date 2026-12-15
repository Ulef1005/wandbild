"""The slot plan with the real style sheets (#432, #433): at 390 and 320 px nothing is wider than the screen, the
day-part labels are not cut mid-word, and the page's text links and buttons carry the app's look. Skipped where no
browser runs, as in CI."""
import functools
import http.server
import threading
from pathlib import Path

import pytest

from test_plan_editor_client import Api, Quiet
from test_render import chromium_runs

ROOT = Path(__file__).resolve().parent.parent
SHEETS = ["/design/tokens/tokens.css", "/design/tokens/wandbild-tokens.css", "/design/components/components.css",
          "/design/components/admin.css", "/app.css"]


class Both(Quiet):
    """The web folder at /, the design folder at /design, as the app serves them."""

    def translate_path(self, path):
        if path.startswith("/design/"):
            return str(ROOT / path.lstrip("/").split("?")[0])
        return super().translate_path(path)


@pytest.fixture(scope="module")
def server():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Both, directory=str(ROOT / "web")))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


@pytest.fixture(scope="module")
def browser():
    if not chromium_runs():
        pytest.skip("needs Playwright and its Chromium (CI has no browser)")
    import os
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        yield p.chromium.launch(executable_path=os.environ.get("APP_CHROMIUM") or None)


@pytest.fixture
def show(browser, server):
    pages = []

    def make(width):
        page = browser.new_page(viewport={"width": width, "height": 900})
        pages.append(page)
        api = Api()
        page.route("**/api/v1/**", api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (sheets) => {
            for (const href of sheets) { const link = document.createElement('link'); link.rel = 'stylesheet'; link.href = href; document.head.appendChild(link); }
            await new Promise(done => setTimeout(done, 400));
            document.body.innerHTML = '<div id="root" class="wb"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {SlotPlan} = await import('/plan-editor.js');
            render(html`<${SlotPlan} token="tok" canEdit=${true} />`, document.getElementById('root'));
        }""", SHEETS)
        page.wait_for_selector(".timeline")
        if width <= 720:
            page.wait_for_selector(".slotcard")
        return page
    yield make
    for page in pages:
        page.close()


def overflow(page):
    return page.evaluate("document.documentElement.scrollWidth - window.innerWidth")


def test_nothing_in_the_slot_plan_is_wider_than_the_screen(show):
    for width in (390, 320):
        page = show(width)
        assert overflow(page) <= 0, width
        wide = page.evaluate("""() => { const card = document.querySelector('.slotcard').getBoundingClientRect();
            return [...document.querySelectorAll('.slotcard > .row > *')].filter(el => el.getBoundingClientRect().right > card.right + 0.5).map(el => el.className || el.tagName); }""")
        assert wide == [], (width, wide)
        remove = page.locator(".slotcard .icbtn").first.bounding_box()
        assert remove["width"] >= 44 and remove["height"] >= 44


def test_a_day_part_label_that_does_not_fit_ends_in_an_ellipsis_and_keeps_its_name(show):
    page = show(320)
    bars = page.evaluate("""() => [...document.querySelectorAll('.timeline > span')].map(el => { const inner = el.querySelector('.tl');
        return [el.getAttribute('title'), inner && inner.textContent, inner && getComputedStyle(inner).textOverflow]; })""")
    assert [name for name, _, _ in bars] == [text for _, text, _ in bars] and len(bars) == 5
    assert all(overflow_style == "ellipsis" for _, _, overflow_style in bars)


def test_a_text_link_has_the_text_colour_and_the_two_actions_beside_it_are_buttons(show):
    page = show(390)
    page.locator(".slotcard").first.locator("text=Edit").first.click()
    page.wait_for_selector("text=Information, and where it goes")
    text = page.evaluate("getComputedStyle(document.querySelector('.wb')).color")
    looks = page.evaluate("""() => [...document.querySelectorAll('.wb a')].map(el => [el.textContent.trim(), el.className, getComputedStyle(el).color])""")
    assert looks, "no link found"
    for name, kind, colour in looks:
        assert colour != "rgb(0, 0, 238)" and colour != "rgb(85, 26, 139)", (name, kind, colour)
        if "link" in kind.split():
            assert colour == text, (name, colour)
    assert {name for name, kind, _ in looks if "btn" in kind.split()} >= {"Edit templates"}
    tops = page.evaluate("""() => { const edit = [...document.querySelectorAll('a')].find(el => el.textContent.trim() === 'Edit templates');
        const label = [...document.querySelectorAll('label.f')].find(el => el.textContent.startsWith('Information'));
        return [edit.getBoundingClientRect().bottom, label.getBoundingClientRect().top]; }""")
    assert tops[0] <= tops[1]


def test_on_a_phone_the_name_has_its_own_line_the_bar_is_full_width_and_a_key_names_each_part(show):
    for width in (390, 430):
        page = show(width)
        page.evaluate("document.querySelector('.slotcard .row input:not(.time)').value = 'Afternoon'")
        name = page.evaluate("""() => { const input = document.querySelector('.slotcard .row input:not(.time)'); const time = document.querySelector('.slotcard .row input.time');
            const card = document.querySelector('.slotcard').getBoundingClientRect(); return {full: input.scrollWidth <= input.clientWidth, top: input.getBoundingClientRect().bottom,
            timeTop: time.getBoundingClientRect().top, inCard: input.getBoundingClientRect().right <= card.right + 0.5}; }""")
        assert name["full"] and name["inCard"] and name["timeTop"] >= name["top"] - 1, (width, name)
        bar = page.evaluate("""() => { const bar = document.querySelector('.timeline').getBoundingClientRect(); const card = document.querySelector('.slotcard').getBoundingClientRect();
            return [Math.round(bar.width), Math.round(card.width)]; }""")
        assert abs(bar[0] - bar[1]) <= 1, (width, bar)
        key = page.evaluate("""() => [...document.querySelectorAll('.tlkey li')].map(li => li.textContent.trim())""")
        starts = page.evaluate("""() => [...document.querySelectorAll('.timeline > span')].map(span => span.getAttribute('title'))""")
        assert len(key) == len(starts) and all(text.startswith(name_) for text, name_ in zip(key, starts)) and all(":" in text for text in key)
        assert page.locator(".tlkey").is_visible() and not page.locator(".timeline .tl").first.is_visible()


def test_on_a_wide_screen_the_key_is_hidden_and_the_bar_keeps_its_labels(show):
    page = show(1000)
    assert not page.locator(".tlkey").is_visible() and page.locator(".timeline .tl").first.is_visible()
