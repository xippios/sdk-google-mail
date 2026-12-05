"""``scripts/refresh_upstream.py``: what its ``Snapshot`` declares and its own hook, offline.

Core's frame, ``xippios.core.refresh``, fetches, checks the attribution, writes
``FETCHED.md`` with its row of ``OBSERVED.md`` and compares with ``--check``, and core's own
tests hold each (sdk-core ADR-0062). The tests here read the declaration and call the hook,
``reduce``; nothing here sends a request.
"""

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from xippios.core.refresh import Response, Snapshot, dump_json

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "refresh_upstream.py"
UPSTREAM = ROOT / "docs" / "upstream"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("refresh_upstream", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def page_of(script: ModuleType, file: str) -> Any:
    """The declared page that ``file`` is kept from."""
    return next(page for page in script.SNAPSHOT.pages if page.file == file)


def served(url: str, body: str, content_type: str = "text/html; charset=utf-8") -> Response:
    """The frame's ``Response`` with ``body``.

    The response is an input of the test, not an answer from Gmail.
    """
    return Response(
        url=url,
        status=200,
        body=body.encode("utf-8"),
        content_type=content_type,
        etag=None,
        last_modified=None,
        redirects=(),
    )


# The declaration -----------------------------------------------------------------------


def test_the_script_declares_a_snapshot_of_core_s_frame(script: ModuleType) -> None:
    snapshot = script.SNAPSHOT
    assert isinstance(snapshot, Snapshot)
    assert (snapshot.name, snapshot.slug, snapshot.out) == ("Gmail", "google-mail", UPSTREAM)
    assert (snapshot.client, snapshot.variables) == (None, ()), "no credential is sent or read"


def test_the_snapshot_declares_every_file_it_keeps(script: ModuleType) -> None:
    """Each file under ``docs/upstream/`` but the two that the frame names has its page."""
    kept = {path.relative_to(UPSTREAM).as_posix() for path in UPSTREAM.rglob("*") if path.is_file()}
    declared = [page.file for page in script.SNAPSHOT.pages]
    assert sorted(declared) == sorted(kept - {"FETCHED.md", "OBSERVED.md"})


def test_every_row_s_note_says_why_it_records_no_size(script: ModuleType) -> None:
    """The frame leaves the reason of a row without size, sha256 or ETag to its note."""
    for page in script.SNAPSHOT.pages:
        assert not page.stable, page.url
        assert page.note.startswith("the body changes on every request"), page.url


def test_every_statement_is_checked_on_a_page_the_script_reads(script: ModuleType) -> None:
    """The frame looks for a statement on its ``source`` alone, so each names a page here."""
    read = {page.url for page in script.SNAPSHOT.pages}
    for statement in script.SNAPSHOT.attribution:
        assert statement.source in read, statement.text


def test_each_page_cited_without_a_copy_has_its_reason(script: ModuleType) -> None:
    """The REST reference, the terms that the attribution cites and the page on usage tiers
    that the README cites are pages the capture never requests, so ``FETCHED.md`` lists each
    under ``Not fetched`` (conventions §3; sdk-core ADR-0028, decision 6)."""
    read = {page.url for page in script.SNAPSHOT.pages}
    left_out = {entry.url: entry.reason for entry in script.SNAPSHOT.not_fetched}
    linked = {entry.link for entry in script.SNAPSHOT.attribution if entry.link}
    cited = {script.USAGE_TIERS_URL}
    assert {script.DOCS_URL, script.SITE_POLICIES_URL, *linked, *cited} == left_out.keys()
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert all(url in readme for url in cited), "the README cites it"
    assert all("the README cites" in left_out[url] for url in cited)
    assert not read & left_out.keys()
    assert f"`{script.SPEC_FILE}`" in left_out[script.DOCS_URL], "what is kept in its place"
    assert all("no API documentation" in left_out[url] for url in linked)


# The hook: the discovery document --------------------------------------------------------


def members_reversed(value: Any) -> Any:
    """``value`` with the members of every object in the opposite order."""
    if isinstance(value, dict):
        return {key: members_reversed(value[key]) for key in reversed(value)}
    if isinstance(value, list):
        return [members_reversed(item) for item in value]
    return value


def test_the_discovery_document_is_kept_whatever_the_order_it_is_served_in(
    script: ModuleType,
) -> None:
    """The service orders the members of every object anew on each request. The document of
    ``docs/upstream/discovery.json``, its members reversed, gives the file back byte for byte."""
    page = page_of(script, "discovery.json")
    recorded = (UPSTREAM / "discovery.json").read_bytes()
    shuffled = dump_json(members_reversed(json.loads(recorded))).decode("utf-8")
    assert shuffled.encode("utf-8") != recorded
    answer = served(page.url, shuffled, "application/json; charset=UTF-8")
    assert script.reduce(page, answer) == recorded


def test_another_discovery_document_stops_the_run(script: ModuleType) -> None:
    page = page_of(script, "discovery.json")
    other = {"kind": "discovery#restDescription", "name": "drive", "version": "v3"}
    with pytest.raises(SystemExit, match="it is not Gmail v1's discovery document"):
        script.reduce(page, served(page.url, dump_json(other).decode("utf-8")))


# The hook: an HTML page --------------------------------------------------------------------


def devsite(script: ModuleType, *, title: str, article: str) -> str:
    """A developers.google.com page as the converter reads one: title, article and footer."""
    return (
        "<!doctype html><html><body><nav>Navigation</nav><article>"
        f'<h1 class="devsite-page-title">{title} <devsite-actions>Save</devsite-actions></h1>'
        f'<div class="devsite-article-body">{article}</div></article>'
        f"<devsite-content-footer><p>{script.DEVSITE_FOOTER}</p>"
        "<p>Last updated 2026-12-01 UTC.</p></devsite-content-footer></body></html>"
    )


def test_a_page_becomes_its_title_its_article_and_its_footer(script: ModuleType) -> None:
    page = page_of(script, "pages/handle-errors.md")
    article = (
        "<!-- a comment --><p>See <a href='/gmail/x'>the guide</a> on <code>error_code</code>.</p>"
        "<aside><strong>Note:</strong> read this.</aside>"
        "<devsite-feedback>Was this helpful?</devsite-feedback>"
        "<span class='material-icons'>check_circle</span>"
    )
    text = script.reduce(
        page, served(page.url, devsite(script, title="Resolve errors", article=article))
    ).decode("utf-8")
    assert text == (
        f"Converted by `scripts/refresh_upstream.py` from {page.url}; see `../FETCHED.md`.\n\n"
        "# Resolve errors\n\n"
        "See [the guide](https://developers.google.com/gmail/x) on `error_code`.\n\n"
        "> **Note:** read this.\n\n"
        f"{script.DEVSITE_FOOTER}\n\n"
        "Last updated 2026-12-01 UTC.\n"
    ), "the navigation, the widgets and the icons left out"


def test_a_path_through_the_console_stays_one_sentence(script: ModuleType) -> None:
    """The quota page prints a path's ``>`` at the start of a line, after an icon: no line of
    the Markdown starts a quote there, and the dropped icon leaves no blank line."""
    page = page_of(script, "pages/handle-errors.md")
    article = (
        "<p>Click <strong>Menu</strong>\n<span class='material-icons'>menu</span>\n"
        "<span aria-label='and then'>&gt;</span> <strong>Dashboard</strong>.</p>"
    )
    text = script.reduce(
        page, served(page.url, devsite(script, title="Resolve errors", article=article))
    ).decode("utf-8")
    assert "\n\nClick **Menu**\n\\> **Dashboard**.\n\n" in text


def test_a_table_with_merged_cells_stays_html(script: ModuleType) -> None:
    page = page_of(script, "pages/quota.md")
    table = (
        "<table><tr><th colspan='2' class='x'>Limits</th></tr><tr><td>a</td><td>b</td></tr></table>"
    )
    text = script.reduce(
        page,
        served(page.url, devsite(script, title="Gmail API and MCP server quotas", article=table)),
    ).decode("utf-8")
    assert (
        '\n\n<table>\n<tr><th colspan="2">Limits</th></tr>\n<tr><td>a</td><td>b</td></tr>\n'
        "</table>\n\n"
    ) in text


@pytest.mark.parametrize(
    ("title", "article", "what"),
    [
        ("Fehler beheben", "<p>x</p>", "the title is 'Fehler beheben', not 'Resolve errors'"),
        ("Resolve errors", "<new-widget>x</new-widget>", "an element <new-widget>"),
        (
            "Resolve errors",
            "<table><tr><td rowspan='2'>x</td></tr></table>",
            "1 tables kept as HTML, where 0 were known",
        ),
    ],
    ids=["title", "element", "table"],
)
def test_a_page_the_converter_does_not_know_stops_the_run(
    script: ModuleType, title: str, article: str, what: str
) -> None:
    page = page_of(script, "pages/handle-errors.md")
    with pytest.raises(SystemExit) as info:
        script.reduce(page, served(page.url, devsite(script, title=title, article=article)))
    assert what in str(info.value)
    assert "Nothing was written." in str(info.value)
