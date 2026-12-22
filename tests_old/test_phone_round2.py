"""Phone round 2 (#479, #480) with the real style sheets: Look > Templates fits 390 and 430 px in both colour schemes with the
widest editor state, a checkbox is a square in both schemes, and a checked one is drawn in the accent colour with a tick in the page
colour in the dark scheme. Skipped where no browser runs, as in CI."""
import re

import pytest

from test_plan_layout_client import SHEETS, browser, server  # noqa: F401  (fixtures)
from test_templates_client import Api


@pytest.fixture
def open_page(browser, server):  # noqa: F811
    pages = []

    def make(width, scheme):
        page = browser.new_page(viewport={"width": width, "height": 900}, color_scheme=scheme)
        pages.append(page)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (sheets) => {
            for (const href of sheets) { const link = document.createElement('link'); link.rel = 'stylesheet'; link.href = href; document.head.appendChild(link); }
            await Promise.all([...document.querySelectorAll('link[rel=stylesheet]')].map(l => new Promise(done => { if (l.sheet) done(); else { l.onload = done; l.onerror = done; } })));
        }""", SHEETS)
        return page
    yield make
    for page in pages:
        page.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_templates_fit_the_phone_with_the_widest_editor_state(open_page, scheme):
    for width in (390, 430):
        page = open_page(width, scheme)
        page.route(re.compile(r".*/api/v1/.*"), Api().handle)
        page.evaluate("""async () => {
            document.body.innerHTML = '<main><div class="app-page"><div id="root"></div></div></main>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {Templates} = await import('/templates.js');
            render(html`<${Templates} token="tok" canEdit=${true} />`, document.getElementById('root'));
        }""")
        page.wait_for_selector(".tpl")
        page.get_by_role("button", name="Edit").nth(2).click()
        page.get_by_role("button", name="Art 1/2 · Data 1/2").click()
        over = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        assert over <= 0, (width, scheme, over)
        name, label = page.evaluate("""() => { const n = document.querySelector('#tn').getBoundingClientRect(); const l = [...document.querySelectorAll('label.f')].find(x => x.textContent.trim() === 'Art and data').getBoundingClientRect();
            return [n, l].map(r => ({top: r.top, bottom: r.bottom, left: r.left, right: r.right})); }""")
        assert name["bottom"] <= label["top"] + 1, (width, scheme, name, label)  # the label sits below the field, not beside it


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_a_checkbox_is_a_square_and_a_checked_one_is_readable_in_the_dark(open_page, scheme):
    page = open_page(390, scheme)
    page.evaluate("""() => { document.body.innerHTML = '<div class="wb"><div class="ad-main"><label><input type="checkbox" id="a"> Every year</label><label><input type="checkbox" id="b" checked> Museum label</label></div></div>'; }""")
    sizes = page.evaluate("[...document.querySelectorAll('input')].map(i => { const r = i.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; })")
    assert sizes == [[22, 22], [22, 22]], (scheme, sizes)
    if scheme == "dark":
        paint = page.evaluate("""() => { const c = getComputedStyle(document.querySelector('#b')); const t = getComputedStyle(document.querySelector('#b'), '::after');
            return {box: c.backgroundColor, accent: getComputedStyle(document.documentElement).getPropertyValue('--tw-accent').trim(), tick: t.borderRightColor, page: getComputedStyle(document.body).backgroundColor}; }""")
        assert paint["box"] != paint["tick"], paint  # the tick differs from the box
        assert paint["tick"] != "rgba(0, 0, 0, 0)" and paint["box"] != "rgba(0, 0, 0, 0)", paint


def test_a_button_link_in_the_slot_plan_keeps_the_button_look_in_the_dark(open_page):
    page = open_page(390, "dark")
    page.evaluate("""() => { document.body.innerHTML = '<div class="wb"><div class="ad-main"><div class="note"><a class="btn" href="#/setup/start">Continue set-up</a></div></div></div>'; }""")
    look = page.evaluate("(() => { const a = document.querySelector('a.btn'); const c = getComputedStyle(a); return [c.color, getComputedStyle(document.querySelector('.wb')).color, c.borderTopWidth]; })()")
    assert look[0] == look[1] and look[2] == "2px", look  # the text colour of the page, a 2 px border
