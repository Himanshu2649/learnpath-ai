"""FR-2.4: revision notes are Markdown, rendered as *sanitized* HTML.

Two layers, so one mistake can't become an XSS hole:
1. markdown-it renders CommonMark with raw HTML disabled: "<script>" in the Markdown is shown
   as text, not run.
2. nh3 (an HTML sanitizer) then keeps only an allow-list of tags and http/https/mailto links,
   which also removes javascript: URLs and event-handler attributes.
"""

import nh3
from markdown_it import MarkdownIt

_md = MarkdownIt("commonmark", {"html": False}).disable("image")
ALLOWED_TAGS = {"h1", "h2", "h3", "h4", "p", "ul", "ol", "li", "strong", "em", "code", "pre",
                "blockquote", "a", "br", "hr"}


def render_markdown(text: str) -> str:
    html = _md.render(text or "")
    return nh3.clean(html, tags=ALLOWED_TAGS, attributes={"a": {"href"}},
                     url_schemes={"http", "https", "mailto"}, link_rel="noopener noreferrer")
