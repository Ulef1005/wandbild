"""The check of a design file (#27 slice 6a): a good fragment is rewritten from what the check understood, and every hostile
one is refused whole. No route and no TV output here; the render child runs scripts, so these refusals are the defence."""
import hashlib

import pytest

from wandbild import designcheck
from wandbild.designcheck import DesignRefused, check, render

GOOD = b'<div class="big">{{ today }}</div>\n<p>Birch: {{ pollen.birch }} of {{daily.0.max}}</p>'


def test_a_good_fragment_is_rewritten_with_its_keys_and_the_hash_of_its_bytes():
    found = check(GOOD)
    assert found.keys == ("today", "pollen.birch", "daily.0.max")
    assert found.markup == '<div class="big">{{today}}</div>\n<p>Birch: {{pollen.birch}} of {{daily.0.max}}</p>'
    assert found.sha256 == hashlib.sha256(GOOD).hexdigest()


def test_render_escapes_each_value_and_never_reads_a_value_as_a_placeholder():
    found = check(b"<p>{{ a }} {{ b }}</p>")
    assert render(found, {"a": "<script>x</script>", "b": "{{ a }}"}) == "<p>&lt;script&gt;x&lt;/script&gt; {{ a }}</p>"
    assert render(check(b"<b>{{ n }} {{ gone }}</b>"), {"n": 3, "gone": None}) == "<b>3 </b>"
    assert render(check(b'<b>{{ q }}</b>'), {"q": 'a"b\'c&d'}) == "<b>a&quot;b&#x27;c&amp;d</b>"


@pytest.mark.parametrize("data", [{}, {"a": {"b": 1}}, {"a": [1]}])
def test_render_names_a_key_the_data_lacks_or_holds_a_tree_for(data):
    with pytest.raises(KeyError):
        render(check(b"<b>{{ a.b.c }}</b>" if data == {"a": {"b": 1}} else b"<b>{{ a }}</b>"), data)


def test_a_list_position_and_a_nested_key_are_read():
    assert render(check(b"{{ list.1.v }}"), {"list": [{"v": 1}, {"v": 2}]}) == "2"


@pytest.mark.parametrize(("fragment", "why"), [
    (b"<script>alert(1)</script>", "script"),
    (b"<SCRIPT >alert(1)</SCRIPT>", "script"),
    (b"<scr<script>ipt>alert(1)</scr</script>ipt>", "not allowed"),
    (b'<img src=x onerror="alert(1)">', "img"),
    (b'<div onclick="x()">a</div>', "onclick"),
    (b'<div onmouseover=x()>a</div>', "onmouseover"),
    (b'<a href="javascript:alert(1)">a</a>', "<a>"),
    (b'<div style="background:url(http://evil/x)">a</div>', "style"),
    (b"<style>.a{background:url(file:///etc/passwd)}</style>", "style"),
    (b'<div id="x">a</div>', "id"),
    (b'<div src="file:///etc/passwd">a</div>', "src"),
    (b'<div srcset="x">a</div>', "srcset"),
    (b'<div action="x">a</div>', "action"),
    (b'<div xlink:href="x">a</div>', "xlink:href"),
    (b'<div data-x="1">a</div>', "data-x"),
    (b'<div class="big" class="big">a</div>', "twice"),
    (b'<div class="wall">a</div>', "wall"),
    (b'<div class="big tpl">a</div>', "tpl"),
    (b'<div class="hang">a</div>', "hang"),
    (b'<div class="pic">a</div>', "pic"),
    (b'<svg onload="x()"></svg>', "svg"),
    (b"<iframe src=x></iframe>", "iframe"),
    (b"<object data=x></object>", "object"),
    (b"<link rel=stylesheet href=x>", "link"),
    (b"<meta http-equiv=refresh content=0>", "meta"),
    (b"<base href=x>", "base"),
    (b"<form action=x><input></form>", "form"),
    (b"<math><mi>x</mi></math>", "math"),
    (b"<template>x</template>", "template"),
    (b"<!-- comment -->", "comment"),
    (b"<![CDATA[x]]>", "declaration"),
    (b"<!DOCTYPE html><div>a</div>", "declaration"),
    (b"<?php echo 1 ?>", "processing"),
    (b"<div>unclosed", "never closed"),
    (b"</div>", "closes nothing"),
    (b"<div></span>", "closes nothing"),
    (b"<p><b>x</p></b>", "closes nothing"),
    (b"{{ a", "placeholder"),
    (b"a }} b", "placeholder"),
    (b"{{ A.B }}", "placeholder"),
    (b"{{ a-b }}", "placeholder"),
    (b"{{ a.b() }}", "placeholder"),
    (b"{{ }}", "placeholder"),
    (b"{% if x %}", "placeholder"),
    (b"&#123;&#123; a &#125;&#125;", "brace"),
    (b"&lbrace;&lbrace; a }}", "brace"),
    (b"&nosuchname;", "not a known"),
    (b"a\x00b", "control"),
    (b"\xff\xfe<div>", "UTF-8"),
    (b"<p>{</br>{a}</br>}</br>}</p>", "</br>"),
    (b"<p>&#" + b"9" * 5000 + b";</p>", "character reference"),
    (b'<div class="&#' + b"9" * 5000 + b'">x</div>', "character reference"),
    (b'<div class="" class="big">x</div>', "twice"),
    (b"<p>{%</>% if x %}</p>", "placeholder"),
    (b"", "empty"),
    (b"   \n ", "empty"),
])
def test_a_hostile_or_broken_fragment_is_refused_whole(fragment, why):
    with pytest.raises(DesignRefused) as caught:
        check(fragment)
    assert why in str(caught.value), str(caught.value)


def test_a_placeholder_cut_by_a_dropped_token_is_one_recorded_placeholder_or_refused():
    found = check(b"<p>{{a}</>}</p>")  # `</>` is dropped by the parser; the text is read whole, so the key is recorded
    assert found.keys == ("a",) and found.markup == "<p>{{a}}</p>"
    assert all(key in found.markup for key in found.keys)
    with pytest.raises(DesignRefused):
        check(b"<p>{{a}&amp;}</p>")


def test_a_placeholder_never_sits_in_an_attribute():
    for fragment in (b'<div class="{{ a }}">x</div>', b'<div title="{{ a }}">x</div>', b"<div {{ a }}>x</div>"):
        with pytest.raises(DesignRefused):
            check(fragment)


def test_a_tag_name_or_class_written_in_odd_case_is_judged_as_the_browser_reads_it():
    assert check(b'<DIV CLASS="big">x</DIV>').markup == '<div class="big">x</div>'
    with pytest.raises(DesignRefused):
        check(b'<DIV CLASS="WALL">x</DIV>')


def test_text_is_written_out_escaped_so_a_bare_angle_bracket_stays_text():
    assert check(b"<p>1 < 2 &amp; 3 > 2</p>").markup == "<p>1 &lt; 2 &amp; 3 &gt; 2</p>"
    assert check("<p>Grad &deg; &#252;</p>".encode()).markup == "<p>Grad ° ü</p>"


def test_the_size_depth_and_tag_caps_hold():
    with pytest.raises(DesignRefused, match="larger"):
        check(b"<p>" + b"a" * designcheck.MAX_BYTES + b"</p>")
    check(b"<p>" + b"a" * (designcheck.MAX_BYTES - 7) + b"</p>")  # exactly at the cap is fine
    with pytest.raises(DesignRefused, match="deeper"):
        check(b"<div>" * (designcheck.MAX_DEPTH + 1) + b"</div>" * (designcheck.MAX_DEPTH + 1))
    with pytest.raises(DesignRefused, match="tags"):
        check(b"<b>x</b>" * (designcheck.MAX_TAGS + 1))


def test_a_void_br_is_kept_and_a_self_closed_tag_is_closed():
    assert check(b"a<br>b<br/>c<span/>").markup == "a<br>b<br>c<span></span>"


def test_the_class_list_names_no_class_that_places_something_on_the_screen():
    assert not designcheck.CLASSES & {"wall", "tpl", "hang", "art", "pic", "nopic", "side", "top", "joke", "wb", "block", "plan", "tomorrow"}
    assert all(name in open("design/components/blocks.css").read() for name in designcheck.CLASSES)


def test_check_takes_the_bytes_that_are_hashed_not_a_string():
    with pytest.raises(TypeError):
        check("<p>x</p>")  # type: ignore[arg-type]
