"""Art pages on a phone with the real style sheets (#456): a picture card's Edit and Preview keep icon and label on one
line inside the button, the import's Kind options stack inside the width, a numbered list keeps its numbers inside the
margin. The markup is the pages' own; skipped where no browser runs, as in CI."""
import pytest

from test_plan_layout_client import SHEETS, browser, server  # noqa: F401  (fixtures)

ICON = '<svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true"><path d="M5 5h14v14H5z"/></svg>'
KINDS = ["The AI decides per picture", "All posters", "All artworks", "All drawings", "All photos"]


@pytest.fixture
def phone(browser, server):  # noqa: F811
    pages = []

    def make(width, scheme="light"):
        page = browser.new_page(viewport={"width": width, "height": 900}, color_scheme=scheme)
        pages.append(page)
        page.goto(f"{server}/vendor/README.md")
        kinds = "".join(f'<button type="button" aria-pressed="{str(i == 0).lower()}">{text}</button>' for i, text in enumerate(KINDS))
        page.evaluate("""async ([sheets, icon, kinds]) => {
            for (const href of sheets) { const link = document.createElement('link'); link.rel = 'stylesheet'; link.href = href; document.head.appendChild(link); }
            await Promise.all([...document.querySelectorAll('link[rel=stylesheet]')].map(l => new Promise(done => { if (l.sheet) done(); else { l.onload = done; l.onerror = done; } })));
            document.body.innerHTML = `<div class="wb"><div class="ad-main">
              <div class="cards"><article class="card"><h3>Evening Snow</h3><div class="row tight"><a class="btn sm" href="#">${icon}Edit</a><button type="button" class="btn sm">${icon}Preview</button></div></article><article class="card"><h3>Second</h3><div class="row tight"><a class="btn sm" href="#">${icon}Edit</a><button type="button" class="btn sm">${icon}Preview</button></div></article></div>
              <section><label class="f" id="lKind">Kind</label><div class="range kindpick" role="group" aria-labelledby="lKind">${kinds}</div>
              <h2>How it works</h2><ol class="howto"><li>Wandbild skips pictures the vault already has.</li><li>Second.</li></ol></section></div></div>`;
        }""", [SHEETS, ICON, kinds])
        return page
    yield make
    for page in pages:
        page.close()


def test_edit_and_preview_keep_icon_and_label_on_one_line_inside_the_button(phone):
    for width in (390, 320):
        page = phone(width)
        for name in ("Edit", "Preview"):
            box = page.evaluate("""(name) => { const b = [...document.querySelectorAll('.card .btn')].filter(el => el.textContent.trim() === name)[0];
                const r = b.getBoundingClientRect(); const i = b.querySelector('svg').getBoundingClientRect();
                const range = document.createRange(); range.selectNodeContents(b); range.setStart(b.lastChild, 0); const t = range.getBoundingClientRect();
                return {fits: b.scrollWidth <= b.clientWidth, same: Math.abs((i.top + i.bottom) / 2 - (t.top + t.bottom) / 2) < 6, inside: t.right <= r.right && i.left >= r.left, hit: r.height}; }""", name)
            assert box["fits"] and box["same"] and box["inside"] and box["hit"] >= 44, (width, name, box)


def test_the_kind_options_stack_at_the_content_width_without_clipping(phone):
    for width in (390, 320):
        page = phone(width)
        boxes = page.evaluate("""() => { const group = document.querySelector('.range').getBoundingClientRect();
            return {width: group.width, win: window.innerWidth, over: document.documentElement.scrollWidth - window.innerWidth,
                    buttons: [...document.querySelectorAll('.range button')].map(b => { const r = b.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.width), Math.round(r.height)]; })}; }""")
        assert boxes["over"] <= 0 and boxes["width"] <= boxes["win"], (width, boxes)
        lefts = {left for left, _, _ in boxes["buttons"]}
        assert len(lefts) == 1 and all(height <= 60 for _, _, height in boxes["buttons"]), (width, boxes)  # one column, one line each


def test_the_numbers_of_a_list_stay_inside_the_margin(phone):
    for width in (390, 320):
        page = phone(width)
        pad = page.evaluate("parseFloat(getComputedStyle(document.querySelector('ol.howto')).paddingLeft)")
        assert pad >= 16, (width, pad)  # the marker hangs in this padding


def test_desktop_and_other_lists_and_kind_groups_are_unchanged(phone):
    page = phone(1280)
    page.evaluate("""() => { const d = document.createElement('div'); d.className = 'ad-main';
        d.innerHTML = '<div class="range" id="other"><button>A</button><button>B</button></div>'; document.querySelector('.wb').appendChild(d); }""")
    other = page.evaluate("getComputedStyle(document.querySelector('#other')).flexDirection")
    assert other == "row"
    assert page.evaluate("getComputedStyle(document.querySelector('.kindpick')).flexDirection") == "row"
    assert page.evaluate("getComputedStyle(document.querySelector('.card .btn')).whiteSpace") == "nowrap"


def test_a_choice_option_keeps_one_line_on_a_phone_even_without_a_wb_root(phone):
    page = phone(390)
    page.evaluate("""() => { const d = document.createElement('div'); d.id = 'bare';
        d.innerHTML = '<div class="range wrap" id="art"><button>Art 100 %</button><button>Art 3/4 \u00b7 Data 1/4</button><button>Art 2/3 \u00b7 Data 1/3</button></div>'; document.body.appendChild(d); }""")
    heights = page.evaluate("[...document.querySelectorAll('#art button')].map(b => b.getBoundingClientRect().height)")
    assert max(heights) <= 60, heights


def test_a_secrets_name_sits_on_its_own_line_and_the_table_never_overflows(phone):
    for width in (390, 320):
        page = phone(width)
        page.evaluate("""() => { document.querySelector('.ad-main').innerHTML = '<table class="t sec"><tbody>' + ['HA_LONG_LIVED_TOKEN', 'WANDBILD_CAL_SCHOOLHOLIDAYS'].map(n =>
            `<tr><td style="overflow-wrap:break-word"><b>${n.split(/(?<=_)/).join('<wbr>')}</b><span class="src">Not used yet</span></td><td style="width:110px">Set</td><td style="width:120px"><button class="btn sm">Replace</button></td></tr>`).join('') + '</tbody></table>'; }""")
        box = page.evaluate("""() => ({over: document.documentElement.scrollWidth - window.innerWidth,
            rows: [...document.querySelectorAll('tr')].map(r => [...r.children].map(c => Math.round(c.getBoundingClientRect().top)))})""")
        assert box["over"] <= 0, (width, box)
        assert all(top[0] < top[1] for top in box["rows"]), (width, box)  # the name above the state and the button

def test_the_pinned_framing_preview_paints_the_page_colour_edge_to_edge(phone):
    page = phone(390, "dark")
    page.evaluate("""() => { document.querySelector('.ad-main').innerHTML = '<section class="frm" style="padding:0 20px"><div class="frm-view"><div class="tv"><div class="frm-scr" style="aspect-ratio:16/9"></div></div></div>' + '<p>x</p>'.repeat(60) + '</section>'; window.scrollTo(0, 300); }""")
    style = page.evaluate("(() => { const c = getComputedStyle(document.querySelector('.frm-view')); return [c.boxShadow, c.clipPath, c.backgroundColor, c.position]; })()")
    shadow, clip, background, position = style
    assert position == "sticky" and background in shadow and "inset" in clip, style  # the colour reaches the page edges, the strip stays pinned
    wide = phone(1280, "dark")
    wide.evaluate("document.body.innerHTML = '<div class=\"wb\"><div class=\"frm-view\"></div></div>'")
    assert wide.evaluate("getComputedStyle(document.querySelector('.frm-view')).clipPath") == "none"  # desktop is unchanged
