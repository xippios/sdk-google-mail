"""Refresh the upstream documentation snapshot in ``docs/upstream/`` (``/refresh-upstream``).

Gmail documents its REST API in a discovery document, which the REST reference at
``DOCS_URL`` names ("This service provides the following discovery document"), and on
developers.google.com, Google Identity's OAuth 2.0 pages and the Gmail Help Center. The
script declares its ``Snapshot`` and runs it on core's frame, ``xippios.core.refresh``
(sdk-core ADR-0062), which writes:

- ``discovery.json``: the discovery document, ``SPEC_URL``, with its keys sorted: the
  discovery service serves the members of every object in a new order on each request, so
  the file is the document as fetched, written again in one order;
- ``pages/quota.md``, ``pages/handle-errors.md`` and ``pages/auth-scopes.md``: the Gmail
  API's quotas, its errors and its scopes, from developers.google.com. The quota page holds
  the quota units a minute, each method's units and billing tier bucket, the sending limits,
  the usage tiers with their daily allowances, and the quotas of Google's own Gmail MCP
  server;
- ``pages/search-operators.md``: the Gmail Help article on the search operators that
  ``messages.list``'s ``q`` takes;
- ``pages/oauth2.md``, ``pages/oauth2-native-app.md`` and ``pages/oauth2-web-server.md``:
  Google Identity's OAuth 2.0 overview (refresh-token expiry among it) and its guides for
  desktop apps (the loopback flow with PKCE) and web server applications (the refresh of
  an access token);
- ``FETCHED.md``: written whole in the frame's one form, with a row of ``OBSERVED.md``, the
  notes on what Gmail does but never documents, where that file exists, which the run never
  writes, and with the pages that it never requests, the REST reference, the terms and the
  page on usage tiers that the README cites among them, each with its reason (``NOT_FETCHED``).

What is the script's own is the declaration and its one hook, ``reduce``, which makes each
file's content. An HTML page becomes Markdown with ``markdownify`` (``_Markdown``): a line
naming the URL it was converted from, the page's title, its article, and on
developers.google.com the content footer with its licence and its "Last updated" date; the
navigation, the feedback widgets, the Page Summary the pages mark "Generated with AI" and
the icons are dropped, and a table with merged cells or a nested table stays HTML
(conventions §3). A page the converter does not recognise (another title than ``TITLES``
says, an element it does not know, another number of HTML tables than ``HTML_TABLES``
says) stops the run.

The rest is the frame's. It sends through a client that it builds from the slug, without a
credential, and fetches everything before it writes anything: one request at a time after a
pause, each page asked for once more at most, after a network error, a 5xx or a 429 that
names a wait, and redirects followed on the page's own host alone. It stops, before
writing, when a page states a copyright, a licence or terms of use that ``ATTRIBUTION`` does
not record, or no longer prints or links one recorded from it. Every page's body changes on
each request (a script nonce, the order of attributes in the navigation, the discovery
document's member order), so every page is ``stable=False``: its row records no size, sha256
or ETag and its note says why, and the files are what a refresh diffs. Run from the
repository's root::

    uv run scripts/refresh_upstream.py            # fetch, then write the snapshot
    uv run scripts/refresh_upstream.py --check    # fetch and compare; write nothing

``--check`` exits 1 when a file differs from what upstream serves now, or when
``FETCHED.md`` would change in more than its rows' measures. ``markdownify`` is the source's
own dependency, pinned in the dev group of ``pyproject.toml`` (sdk-core ADR-0062,
decision 1); Beautiful Soup, which it parses with, is reached through it and never imported
here.
"""

import html
import json
import re
from importlib.metadata import version
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

from markdownify import ATX, BACKSLASH, MarkdownConverter
from xippios.core.refresh import (
    NotFetched,
    Page,
    Response,
    Snapshot,
    Statement,
    changed,
    decode,
    dump_json,
    read_json,
    run,
)

ROOT = Path(__file__).resolve().parents[1]
DOCS_URL = "https://developers.google.com/workspace/gmail/api/reference/rest"
"""Where the documentation lives: ``upstream_docs_url`` in ``.copier-answers.yml``."""

GMAIL_DOCS = "https://developers.google.com/workspace/gmail/api"
IDENTITY_DOCS = "https://developers.google.com/identity/protocols/oauth2"
DEVSITE = "developers.google.com"
HELP_CENTER = "support.google.com"
QUOTA_URL = f"{GMAIL_DOCS}/guides/quotas"
HELP_URL = f"https://{HELP_CENTER}/mail/answer/7190"
SITE_POLICIES_URL = f"https://{DEVSITE}/site-policies"
WORKSPACE_TERMS_URL = f"https://{DEVSITE}/workspace/terms"
APIS_TERMS_URL = f"https://{DEVSITE}/terms"
GOOGLE_TERMS_URL = "https://www.google.com/intl/en/policies/terms/"
USAGE_TIERS_URL = f"https://{DEVSITE}/workspace/guides/quota-usage-tiers"
"""The page on usage tiers that the quota page names for its policy's details: the README cites
it by this URL, and the capture does not keep it (``NOT_FETCHED``)."""

HTML_TABLES = {
    "pages/quota.md": 1,
    "pages/oauth2-native-app.md": 4,
    "pages/oauth2-web-server.md": 4,
}
"""How many tables each file keeps as HTML, those with merged cells or a nested table.

A nested table is counted with the table it sits in. ``reduce`` stops the run on any
other count, so the rows' notes stay true (conventions §3).
"""


CHANGES = "the body changes on every request, so no size, sha256 or ETag"
"""How every row's note starts: the frame leaves the reason of a row without them to it."""


def _converted(file: str) -> str:
    tables = HTML_TABLES.get(file, 0)
    note = f"{CHANGES}; converted to Markdown"
    if tables:
        plural = "s" if tables > 1 else ""
        note += f"; {tables} table{plural} with merged cells or a nested table kept as HTML"
    return note


CONVERTED: tuple[tuple[str, str, str], ...] = (
    (QUOTA_URL, "pages/quota.md", "Gmail API and MCP server quotas"),
    (f"{GMAIL_DOCS}/guides/handle-errors", "pages/handle-errors.md", "Resolve errors"),
    (f"{GMAIL_DOCS}/auth/scopes", "pages/auth-scopes.md", "Choose Gmail API scopes"),
    (HELP_URL, "pages/search-operators.md", "Refine searches in Gmail"),
    (IDENTITY_DOCS, "pages/oauth2.md", "Using OAuth 2.0 to Access Google APIs"),
    (f"{IDENTITY_DOCS}/native-app", "pages/oauth2-native-app.md", "OAuth 2.0 for Desktop Apps"),
    (
        f"{IDENTITY_DOCS}/web-server",
        "pages/oauth2-web-server.md",
        "Using OAuth 2.0 for Web Server Applications",
    ),
)
"""The HTML pages kept as Markdown: the URL, the file and the title as printed, its ``<h1>``."""

TITLES = {url: title for url, _, title in CONVERTED}
"""Each converted page's title; another stops the run, so a localised or moved page is not
taken for this one."""

SPEC_URL = "https://gmail.googleapis.com/$discovery/rest?version=v1"
"""The machine-readable API document the documentation names: Gmail's discovery document.

The REST reference at ``DOCS_URL`` names it ("This service provides the following
discovery document") and calls it "a machine-readable specification for describing and
consuming REST APIs"; the script keeps it as ``SPEC_FILE``, after the HTML pages, its keys
sorted (``discovery``), and does not keep the reference's pages.
"""
SPEC_FILE = "discovery.json"
"""The document's path under ``docs/upstream/``, with the extension it is served with."""
SPEC_NOTE = (
    f"{CHANGES}; SPEC_URL, the discovery document, its keys sorted: the service serves the "
    "members of every object in a new order on each request"
)
"""The discovery document's note in ``FETCHED.md``."""

PAGES: tuple[Page, ...] = (
    *(Page(url, file, note=_converted(file), stable=False) for url, file, _ in CONVERTED),
    Page(SPEC_URL, SPEC_FILE, note=SPEC_NOTE, stable=False),
)
"""Every page the snapshot records, in the order of ``FETCHED.md``'s rows."""

DEVSITE_FOOTER = (
    "Except as otherwise noted, the content of this page is licensed under the Creative "
    "Commons Attribution 4.0 License, and code samples are licensed under the Apache 2.0 "
    "License. For details, see the Google Developers Site Policies. Java is a registered "
    "trademark of Oracle and/or its affiliates."
)
"""The content footer of every developers.google.com page, as printed."""

ATTRIBUTION: tuple[Statement, ...] = (
    Statement(
        DEVSITE_FOOTER,
        QUOTA_URL,
        "the content footer of every developers.google.com page here, its links to "
        "https://creativecommons.org/licenses/by/4.0/, "
        f"https://www.apache.org/licenses/LICENSE-2.0 and {SITE_POLICIES_URL}; each Markdown "
        "file made from one keeps the footer and the page's Last updated date, and the run "
        "stops on a page without it",
    ),
    Statement(
        "Terms of Service",
        QUOTA_URL,
        "a link in the site footer of the Gmail API pages",
        WORKSPACE_TERMS_URL,
    ),
    Statement(
        "Terms of Service",
        IDENTITY_DOCS,
        "a link in the site footer of the Google Identity pages",
        APIS_TERMS_URL,
    ),
    Statement(
        "If prompted, read and accept the API's Terms of Service.",
        f"{IDENTITY_DOCS}/native-app",
        "a step of enabling an API in the OAuth 2.0 guides for desktop apps and for web "
        "server applications",
    ),
    Statement("\N{COPYRIGHT SIGN}2026 Google", HELP_URL, "the footer of the Gmail Help article"),
    Statement(
        "Terms of Service",
        HELP_URL,
        "a link in the footer and in the navigation drawer of the Gmail Help article",
        GOOGLE_TERMS_URL,
    ),
)
"""Every copyright line, licence or terms of use the documentation states, as printed.

``FETCHED.md`` lists them under Attribution; the discovery document states none. The frame
checks each on the page it names, which must print it and link it where it is a link, and
stops when any page states one that is not here.
"""

NOT_FETCHED: tuple[NotFetched, ...] = (
    NotFetched(
        DOCS_URL,
        "the REST reference, which the navigation of the Gmail API pages links: it names the "
        f"discovery document, and the snapshot keeps that document, `{SPEC_FILE}`, in place of "
        "the reference's pages",
    ),
    NotFetched(
        SITE_POLICIES_URL,
        "the Google Developers Site Policies, which the content footer of every "
        "developers.google.com page links for the details of its licences: no API "
        "documentation; cited under Attribution",
    ),
    NotFetched(
        WORKSPACE_TERMS_URL,
        "the Terms of Service that the site footer of the Gmail API pages links: terms, no API "
        "documentation; cited under Attribution",
    ),
    NotFetched(
        APIS_TERMS_URL,
        "the Terms of Service that the site footer of the Google Identity pages links: terms, "
        "no API documentation; cited under Attribution",
    ),
    NotFetched(
        GOOGLE_TERMS_URL,
        "the Terms of Service that the Gmail Help article's footer links: terms, no API "
        "documentation; cited under Attribution",
    ),
    NotFetched(
        USAGE_TIERS_URL,
        "Google Workspace's page on usage tiers and quotas, which the quota page names for the "
        "details of its policy on AI agents: a guide across the Workspace APIs, not the Gmail "
        "API's own documentation, which the README cites by its URL; which linked pages the "
        "snapshot keeps is open (https://github.com/xippios/sdk-core/issues/638)",
    ),
)
"""The pages that the documentation links and the package cites, and that no capture requests:
``FETCHED.md`` lists each under ``Not fetched`` with its reason (conventions §3). How far the
other links of a kept page take a row is open (https://github.com/xippios/sdk-core/issues/638)."""

CAPTURE = (
    "The discovery document is kept with its keys sorted: the discovery service serves the "
    "members of every object in a new order on each request, so the script checks that the "
    "fetched text is the document written with `json.dumps(indent=2, ensure_ascii=False)` in "
    "its served order and writes it again with its keys sorted; nothing else changes, and "
    f"arrays keep their order. The REST reference at {DOCS_URL} names the document, which it "
    "calls a machine-readable specification of the API; the script keeps the document and "
    "not the reference's pages. Each HTML page is converted to Markdown with markdownify "
    f"{version('markdownify')} (Beautiful Soup {version('beautifulsoup4')}, html.parser), "
    "headings in ATX style and underscores left unescaped, so that names read as upstream "
    "writes them, links and images made absolute. A developers.google.com page keeps its "
    "title, its `devsite-article-body` and its content footer, with the licence and the Last "
    "updated date; the Gmail Help article keeps its title and its article text (`div.cc`). "
    "Left out: the site's navigation, breadcrumbs and footers, the feedback and rating "
    "widgets, the Page Summary panel of the OAuth 2.0 pages, which they mark "
    '"Generated with AI", icons and buttons. A callout (`aside`) becomes a blockquote. A '
    "table with merged cells (`rowspan`, `colspan`) or a nested table stays HTML, with its "
    "cells' spans, links and inline markup and no other attribute, and its row's note counts "
    "them (conventions §3). Every page's body changes on each request, the HTML pages by a "
    "script nonce and the order of attributes in their navigation, so every row records no "
    "size, sha256 or ETag, and its note says so: the files are what a refresh diffs."
)
"""``FETCHED.md``'s "How this is captured": what is converted, cut or left out, and why."""


def discovery(response: Response) -> bytes:
    """The discovery document with its keys sorted, once its fetched text is checked.

    ``read_json`` stops the run unless the document, written with ``json.dumps(indent=2,
    ensure_ascii=False)`` in the order it was served, is the fetched text, so the file differs
    from that text in the order of object members alone.
    """
    document = read_json(response)
    if not isinstance(document, dict) or (
        document.get("kind"),
        document.get("name"),
        document.get("version"),
    ) != ("discovery#restDescription", "gmail", "v1"):
        raise changed(response.url, "it is not Gmail v1's discovery document")
    return dump_json(json.loads(json.dumps(document, sort_keys=True)))


_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_DROPPED = frozenset(
    {
        "button",
        "devsite-actions",
        "devsite-feedback",
        "devsite-key-takeaways-panel",
        "devsite-thumb-rating",
        "gkms-context-selector",
        "noscript",
        "script",
        "style",
        "svg",
        "template",
    }
)
"""Elements ``_Markdown`` drops with their content: widgets, the Page Summary panel (marked
"Generated with AI"), an empty context selector, and what a reader does not see."""
_UNWRAPPED = frozenset({"devsite-code"})
"""Custom elements whose content is kept: the wrapper of a code block."""
_ICONS = ("material-icons", "material-symbols", "google-symbols")
"""Class prefixes of icon glyphs, whose text is a glyph's name, not documentation."""
_TABLE_TAGS = frozenset({"table", "caption", "thead", "tbody", "tfoot", "tr", "th", "td"})
_KEPT_TAGS = _TABLE_TAGS | {
    "a",
    "b",
    "blockquote",
    "br",
    "code",
    "em",
    "i",
    "li",
    "ol",
    "p",
    "pre",
    "strong",
    "sub",
    "sup",
    "ul",
    "var",
}
"""The tags a table kept as HTML keeps; any other is unwrapped and its text kept."""
_ROWS = frozenset({"table", "thead", "tbody", "tfoot", "tr"})
"""Tags whose whitespace between children is layout, dropped in a table kept as HTML."""
_VOID = frozenset({"br"})
_TOKEN = "XIPPIOSHTMLTABLE{}X"


def _classes(element: Any) -> list[str]:
    value = element.get("class") or []
    return [value] if isinstance(value, str) else [str(name) for name in value]


def _merged(table: Any) -> bool:
    """Whether a table has a merged cell or a table nested in it, which a pipe table loses."""
    cells = table.find_all(["td", "th"])
    spans = any(cell.get(name, "1") != "1" for cell in cells for name in ("colspan", "rowspan"))
    return spans or table.find("table") is not None


def _html(node: Any, pre: bool = False) -> str:
    """A node of a table kept as HTML: kept tags with their spans or ``href``, text escaped."""
    if node.name is None:
        text = html.escape(str(node), quote=False)
        if pre:
            return text
        if not text.strip() and node.parent is not None and node.parent.name in _ROWS:
            return ""
        return re.sub(r"\s+", " ", text)
    inner = "".join(_html(child, pre or node.name == "pre") for child in node.children)
    if node.name not in _KEPT_TAGS:
        return inner
    kept = ("colspan", "rowspan") if node.name in ("th", "td") else ("href",)
    attrs = "".join(
        f' {name}="{html.escape(str(node[name]))}"' for name in kept if node.has_attr(name)
    )
    if node.name in _VOID:
        return f"<{node.name}{attrs}>"
    if not pre and node.name != "pre":
        inner = inner.strip()
    return f"<{node.name}{attrs}>{inner}</{node.name}>"


def _html_table(url: str, table: Any) -> str:
    """A table with merged cells or a nested table as HTML, one line per row of its own."""
    lines = ["<table>"]
    for part in table.find_all(["caption", "tr"]):
        if part.find_parent("table") is table:
            lines.append(_html(part))
    lines.append("</table>")
    text = "\n".join(lines)
    if any(not line.strip() for line in text.split("\n")):
        raise changed(
            url, "a table kept as HTML would hold a blank line, which ends it in Markdown"
        )
    return text


class _Markdown(MarkdownConverter):
    """markdownify for one page: its title and article, the chrome dropped (``CAPTURE``).

    ``convert_soup`` is markdownify's hook for the parsed document: this one picks the
    page's parts, prepares them and renders each; a table kept as HTML is rendered apart
    and put back in place of a token. The elements markdownify hands over are Beautiful
    Soup's, typed ``Any`` here.
    """

    def __init__(self, page: Page) -> None:
        super().__init__(
            heading_style=ATX, bullets="-", escape_underscores=False, newline_style=BACKSLASH
        )
        self.page = page
        self.tables: list[str] = []

    def convert_soup(self, soup: Any) -> str:
        """Render the page's title and parts; stop on a page the script does not know."""
        host = urlsplit(self.page.url).netloc
        if host == DEVSITE:
            title, parts = self._devsite(soup)
        elif host == HELP_CENTER:
            title, parts = self._help_article(soup)
        else:
            raise changed(self.page.url, f"no converter for {host}")
        expected = TITLES[self.page.url]
        if title != expected:
            raise changed(self.page.url, f"the title is {title!r}, not {expected!r}")
        blocks = [f"# {title}"]
        for part in parts:
            self._prepare(part)
            blocks.append(super().convert_soup(part).strip())
        text = "\n\n".join(blocks)
        for index, table in enumerate(self.tables):
            token = _TOKEN.format(index)
            if text.count(f"\n\n{token}\n\n") != 1:
                raise changed(self.page.url, "a table kept as HTML is not a block of its own")
            text = text.replace(token, table)
        return text

    def _one(self, soup: Any, selector: str) -> Any:
        found = soup.select(selector)
        if len(found) != 1:
            raise changed(self.page.url, f"{len(found)} elements match {selector!r}, not one")
        return found[0]

    def _devsite(self, soup: Any) -> tuple[str, list[Any]]:
        """developers.google.com: the title, the article's body and the content footer."""
        heading = self._one(soup, "article h1.devsite-page-title")
        for actions in heading.find_all("devsite-actions"):
            actions.decompose()
        title = " ".join(heading.get_text().split())
        body = self._one(soup, "article div.devsite-article-body")
        footer = self._one(soup, "devsite-content-footer")
        if " ".join(footer.get_text().split()).count(DEVSITE_FOOTER) != 1:
            raise changed(self.page.url, "the content footer does not print DEVSITE_FOOTER")
        return title, [body, footer]

    def _help_article(self, soup: Any) -> tuple[str, list[Any]]:
        """The Gmail Help Center: the article's title and its text, ``div.cc``."""
        heading = self._one(soup, "article section.article-container > h1")
        title = " ".join(heading.get_text().split())
        return title, [self._one(soup, "article div.article-content-container > div.cc")]

    def _prepare(self, root: Any) -> None:
        """Drop the chrome, make links absolute, keep merged tables as HTML (``CAPTURE``)."""
        url = self.page.url
        for element in root.find_all(True):
            if element.decomposed:
                continue
            if element.name in _DROPPED or any(
                name.startswith(_ICONS) for name in _classes(element)
            ):
                element.decompose()
        root.smooth()  # else the line breaks around a dropped icon make a blank line
        for step in root.find_all("span", attrs={"aria-label": "and then"}):
            step.string = r"\>"  # a path through the console; a bare > at a line's start quotes
        for element in root.find_all(True):
            if element.name in _UNWRAPPED:
                element.unwrap()
            elif "-" in element.name:
                raise changed(url, f"an element <{element.name}> the script does not know")
        for link in root.find_all("a", href=True):
            link["href"] = urljoin(url, str(link["href"]).strip())
        for image in root.find_all("img"):
            if image.has_attr("src"):
                image["src"] = urljoin(url, str(image["src"]).strip())
            if image.has_attr("alt"):
                image["alt"] = " ".join(str(image["alt"]).split())
        for aside in root.find_all("aside"):
            aside.name = "blockquote"
        for table in root.find_all("table"):
            if table.find_parent("table") is None and _merged(table):
                self.tables.append(_html_table(url, table))
                table.replace_with(_new_paragraph(table, _TOKEN.format(len(self.tables) - 1)))


def _new_paragraph(anchor: Any, text: str) -> Any:
    """A ``<p>`` holding ``text``, made by the document ``anchor`` belongs to."""
    document = anchor
    while document.parent is not None:
        document = document.parent
    paragraph = document.new_tag("p")
    paragraph.string = text
    return paragraph


def _tidy(markdown: str) -> str:
    """Outside fenced code: no trailing whitespace, no run of blank lines; one final newline."""
    lines: list[str] = []
    fenced = False
    for line in markdown.strip().split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced:
            line = line.rstrip()
            if not line and (not lines or not lines[-1]):
                continue
        lines.append(line)
    return "\n".join(lines) + "\n"


def reduce(page: Page, response: Response) -> bytes:
    """The content ``page``'s file is written with: Markdown, or the sorted discovery document.

    An HTML page goes through ``_Markdown`` after its HTML comments are removed, and the
    file starts with a line naming the URL it was converted from. The run stops with
    ``changed``, before anything is written, on a page the converter does not recognise or
    when the file would keep another number of HTML tables than ``HTML_TABLES`` says.
    """
    if page.file == SPEC_FILE:
        return discovery(response)
    converter = _Markdown(page)
    markdown = converter.convert(_COMMENT.sub("", decode(response)))
    expected = HTML_TABLES.get(page.file or "", 0)
    if len(converter.tables) != expected:
        found = len(converter.tables)
        raise changed(page.url, f"{found} tables kept as HTML, where {expected} were known")
    header = f"Converted by `scripts/refresh_upstream.py` from {page.url}; see `../FETCHED.md`."
    return _tidy(f"{header}\n\n{markdown}").encode("utf-8")


SNAPSHOT = Snapshot(
    name="Gmail",
    slug="google-mail",
    pages=PAGES,
    attribution=ATTRIBUTION,
    not_fetched=NOT_FETCHED,
    capture=CAPTURE,
    out=ROOT / "docs" / "upstream",
    reduce=reduce,
)
"""What core's frame runs: the pages, those left out, the attribution and the one hook."""


if __name__ == "__main__":
    raise SystemExit(run(SNAPSHOT))
