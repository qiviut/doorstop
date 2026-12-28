# SPDX-License-Identifier: LGPL-3.0-only

"""Resolve directly selected parent text and render it as an attributed quotation."""

from html import escape

from doorstop.common import DoorstopError
from doorstop.core.reviews import relationships
from doorstop.core.types import is_tree, iter_items

_TEX = str.maketrans(
    {
        "\\": r"\textbackslash{}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
        **{char: "\\" + char for char in "#$%&_{}"},
    }
)


def _selected(item):
    """Validate metadata once, preserving the stamps of the original links."""
    try:
        attributes = relationships(item)
    except ValueError as exc:
        raise DoorstopError(f"{item.uid}: {exc}") from exc
    for link in item.links:
        if attributes.get(link, {}).get("include_text"):
            yield link


def _sources(item):
    """Snapshot the checked text without expanding the parent's own links."""
    for link in _selected(item):
        if not item.tree:
            raise DoorstopError(f"{item.uid}: cannot resolve {link} without a tree")
        parent = item.tree.find_item(link)
        if link.stamp != parent.stamp():
            raise DoorstopError(f"{item.uid}: suspect parent {link}")
        if not str(parent.text).strip():
            raise DoorstopError(f"{item.uid}: empty parent text {link}")
        yield str(parent.uid), str(parent.text)


def quotations(obj):
    """Validate the entire publication before opening any output files."""
    docs = obj.documents if is_tree(obj) else [obj]
    return {
        item.uid: list(_sources(item))
        for doc in docs
        for item in iter_items(doc)
        if item.get("link_attributes", {}) != {}
    }


def quote_lines(sources, ext):
    """Render literal text with no evaluation of markup or linked commands."""
    for uid, text in sources:
        yield ""
        if ext in (".md", ".html"):
            # Keep the source in a single raw HTML block through Markdown processing.
            literal = escape(text).replace("\n", "&#10;").replace("`", "&#96;")
            yield f"<blockquote><p>Source {escape(uid)}</p><pre>{literal}</pre></blockquote>"
        elif ext == ".tex":
            yield r"\begin{quote}"
            yield r"\textbf{Source " + uid.translate(_TEX) + r"}\par"
            for line in text.splitlines():
                yield line.translate(_TEX) + r"\par"
            yield r"\end{quote}"
        else:
            yield f"Source {uid}"
            for line in text.splitlines():
                yield "    " + line
