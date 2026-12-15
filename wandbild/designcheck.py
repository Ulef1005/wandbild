"""The check of a plug-in's design file (#27 slice 6a, ADR 0013 note of 2026-12-15).

A design is an HTML fragment with `{{ key }}` placeholders. The author's bytes never reach a page: `check` parses them with the
standard library, accepts only a closed list of tags, one attribute (`class`, from a named list), text and placeholders, and
writes the fragment out again from what it understood. The render child runs Chromium with scripts on, so these refusals
are the only defence: a fragment that does not pass is refused whole, never cleaned.

`check` answers the rewritten markup, the placeholder keys and the sha256 of the bytes it read; the approval compares that
hash and compose (slice 6b) uses this markup, so nothing changes between hashing and composing. `render` fills the
placeholders, each value escaped, once: a value is never read as a placeholder.
"""
from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass
from html.parser import HTMLParser

MAX_BYTES = 8192   # a design is a small fragment
MAX_TAGS = 150
MAX_DEPTH = 10

TAGS = frozenset({"div", "span", "p", "b", "i", "em", "strong", "small", "h3", "h4", "ul", "ol", "li",
                  "table", "thead", "tbody", "tr", "th", "td"})
VOID = frozenset({"br"})
# The block classes of design/components/blocks.css that only shape text. Never a class that places something on the
# screen (wall, tpl, hang, pic, nopic, side, top, ...): a fragment could use it to leave its area. More names are added
# here, after design has named them; a name is never added for a plug-in's sake.
CLASSES = frozenset({"big", "row", "bar", "none", "asof", "free"})
PLACEHOLDER = re.compile(r"\{\{\s*([a-z0-9_]+(?:\.[a-z0-9_]+)*)\s*\}\}")
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


class DesignRefused(ValueError):
    """A design file that does not pass; the message says what is wrong."""


@dataclass(frozen=True)
class Checked:
    markup: str            # the rewritten fragment, placeholders as `{{key}}`
    keys: tuple[str, ...]  # every placeholder key, in order of first use
    sha256: str            # of the bytes that were checked


class _Rewriter(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.out: list[str] = []
        self.keys: list[str] = []
        self.stack: list[str] = []
        self.tags = 0
        self.pending = ""  # text not yet written: placeholders are read from it whole, however the parser cut it up

    def _flush(self) -> None:
        text, self.pending = self.pending, ""
        position = 0
        for match in PLACEHOLDER.finditer(text):
            self._plain(text[position:match.start()])
            key = match.group(1)
            if key not in self.keys:
                self.keys.append(key)
            self.out.append("{{" + key + "}}")
            position = match.end()
        self._plain(text[position:])

    def _refuse(self, text: str):
        raise DesignRefused(text)

    def _open(self, tag: str, attrs: list, close: bool) -> None:
        self._flush()
        if tag not in TAGS and tag not in VOID:
            self._refuse(f"<{tag}> is not allowed")
        self.tags += 1
        if self.tags > MAX_TAGS:
            self._refuse(f"more than {MAX_TAGS} tags")
        classes, seen = "", False
        for name, value in attrs:
            if name != "class":
                self._refuse(f"the attribute {name!r} is not allowed (only class)")
            if seen:
                self._refuse("class twice on one tag")
            seen = True
            names = (value or "").split()
            for word in names:
                if word not in CLASSES:
                    self._refuse(f"the class {word!r} is not on the list")
            classes = f' class="{" ".join(names)}"' if names else ""
        if tag in VOID:
            self.out.append(f"<{tag}{classes}>")
            return
        if len(self.stack) >= MAX_DEPTH:
            self._refuse(f"tags nested deeper than {MAX_DEPTH}")
        self.out.append(f"<{tag}{classes}>")
        if close:
            self.out.append(f"</{tag}>")
        else:
            self.stack.append(tag)

    def handle_starttag(self, tag, attrs):
        self._open(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self._open(tag, attrs, tag not in VOID)

    def handle_endtag(self, tag):
        self._flush()
        if tag in VOID:
            self._refuse(f"</{tag}> is not allowed")
        if not self.stack or self.stack[-1] != tag:
            self._refuse(f"</{tag}> closes nothing that is open")
        self.stack.pop()
        self.out.append(f"</{tag}>")

    def _text(self, text: str, literal: bool = False) -> None:
        if CONTROL.search(text):
            self._refuse("a control character in the text")
        if literal and ("{" in text or "}" in text):
            self._refuse("a brace written as a character reference")
        self.pending += text

    def _plain(self, text: str) -> None:
        if "{{" in text or "}}" in text or "{%" in text:
            self._refuse("a { or } that is not a placeholder {{ key }}")
        self.out.append(html.escape(text, quote=True))

    def handle_data(self, data):
        self._text(data)

    def handle_entityref(self, name):
        text = html.unescape(f"&{name};")
        if text == f"&{name};":
            self._refuse(f"&{name}; is not a known character")
        self._text(text, literal=True)

    def handle_charref(self, name):
        text = html.unescape(f"&#{name};")
        if text == f"&#{name};" or not text.strip("\x00"):
            self._refuse(f"&#{name}; is not a character")
        self._text(text, literal=True)

    def handle_comment(self, data):
        self._refuse("a comment")

    def handle_decl(self, decl):
        self._refuse("a declaration")

    def handle_pi(self, data):
        self._refuse("a processing instruction")

    def unknown_decl(self, data):
        self._refuse("a declaration")


def check(source: bytes) -> Checked:
    """The design file's bytes, rewritten from what the check understood; DesignRefused naming the first problem."""
    if not isinstance(source, bytes):
        raise TypeError("a design is checked as bytes, the ones that are hashed")
    if len(source) > MAX_BYTES:
        raise DesignRefused(f"the file is larger than {MAX_BYTES} bytes")
    try:
        text = source.decode("utf-8")
    except UnicodeDecodeError:
        raise DesignRefused("the file is not UTF-8") from None
    parser = _Rewriter()
    try:
        parser.feed(text)
        parser.close()
        parser._flush()
    except DesignRefused:
        raise
    except (ValueError, RecursionError, OverflowError):  # a character reference the standard library cannot read
        raise DesignRefused("a character reference that cannot be read") from None
    if parser.stack:
        raise DesignRefused(f"<{parser.stack[-1]}> is never closed")
    markup = "".join(parser.out).strip()
    if not markup:
        raise DesignRefused("the design is empty")
    return Checked(markup, tuple(parser.keys), hashlib.sha256(source).hexdigest())


def _find(data, key: str):
    """The value at a dotted path of the plug-in's data: object keys and list positions; KeyError when it is not there."""
    value = data
    for part in key.split("."):
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and part.isdigit() and len(part) <= 6 and int(part) < len(value):
            value = value[int(part)]
        else:
            raise KeyError(key)
    if isinstance(value, (dict, list)):
        raise KeyError(key)  # a placeholder holds one value, not a tree
    return value


def render(checked: Checked, data) -> str:
    """The markup with every placeholder replaced by its value, escaped; KeyError (naming the key) when the data lacks one.
    A value is put in once and never read again, so a value holding `{{ x }}` stays text."""
    values = {key: html.escape("" if _find(data, key) is None else str(_find(data, key)), quote=True) for key in checked.keys}
    return PLACEHOLDER.sub(lambda match: values[match.group(1)], checked.markup)
