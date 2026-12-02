"""``docs/upstream/OBSERVED.md`` as committed: what the Gmail API does but never documents.

sdk-core's conventions §3 keep these notes in one file written by hand, which the snapshot
script neither writes nor checks and ``FETCHED.md`` lists in a row of its own, and give each
note its evidence: the probe's date, its operation and its sample, here a recording under
``tests/fixtures/``. Core's family check holds the file's row in ``FETCHED.md``, the label and
the date that open each note's last paragraph and the files its code spans cite (sdk-core
ADR-0044, decision 1). The tests here hold the rest, the package's own (ADR-0044, decision 3):
each probe's operation and sample, the dates of its samples, the one note that every recording
bears on, that no dated note of what Gmail answered stands outside the file, and that no text
cites evidence that this repository does not hold
(https://github.com/xippios/sdk-google-mail/issues/35).
"""

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "xippios" / "google" / "mail"
FIXTURES = ROOT / "tests" / "fixtures"
OBSERVED = ROOT / "docs" / "upstream" / "OBSERVED.md"
DISCOVERY = ROOT / "docs" / "upstream" / "discovery.json"
TOKEN_REQUEST = "POST https://oauth2.googleapis.com/token"
"""The token endpoint's one operation, which the discovery document does not hold."""
SPAN = re.compile(r"`([^`\n]+)`")
DATE = re.compile(r"\b20\d\d-\d\d-\d\d\b")
SAMPLE = re.compile(r"`(tests/fixtures/[^`\s]+\.json)`")
"""A recording under ``tests/fixtures/``, cited from the repository's root."""
REFERENCE = re.compile(r"^\[[^\]\n]+\]: \S+\n?", re.MULTILINE)
"""A link reference definition, which renders as nothing and is no note's paragraph."""
LIMIT_HEADER = re.compile(r"quota|rate-?limit|retry-after", re.IGNORECASE)
"""The name of a header that states a limit, what is left of one or when to try again."""
ANSWER_DATE = re.compile(r"(?<![`\"'])\b20\d\d-\d\d-\d\d\b")
"""A date that may date an answer: one that opens a value in quotes or a code span, a time as
the package shows it, dates none."""
CITED_DATE = re.compile(r"\b(?:decisions? of|amendment) 20\d\d-\d\d-\d\d\b")
"""A date that cites a record, the maintainer's decision or an ADR's amendment, and dates
no answer of Gmail."""
OUTSIDE = re.compile(r"\bF(?:8|19)\b|\bC(?:2)\b|§2\.7|investig(?:ation)")
"""The numbers and the name of the findings outside this repository that the text cited, in a
form that does not find itself here."""
PACKAGE_TEXT = sorted(
    [
        ROOT / "README.md",
        ROOT / "CLAUDE.md",
        ROOT / "docs" / "layout.md",
        ROOT / "scripts" / "record_fixture.py",
        ROOT / "scripts" / "refresh_upstream.py",
        *PACKAGE.rglob("*.py"),
    ]
)
"""The package's own text: its README, ``CLAUDE.md``, its layout, its scripts and modules."""


def notes() -> dict[str, list[str]]:
    """Each note's heading and its paragraphs, each paragraph's lines joined by a space.

    A ``##`` heading groups notes and is none itself.
    """
    text = REFERENCE.sub("", OBSERVED.read_text(encoding="utf-8"))
    parts = re.split(r"^(##|###) (.+)$", text, flags=re.MULTILINE)
    return {
        heading: [" ".join(block.split()) for block in body.split("\n\n") if block.strip()]
        for level, heading, body in zip(parts[1::3], parts[2::3], parts[3::3], strict=True)
        if level == "###"
    }


def method_ids(resource: dict[str, Any]) -> Iterator[str]:
    """The id of every method of the discovery document under ``resource``, at any depth."""
    for method in resource.get("methods", {}).values():
        yield method["id"]
    for inner in resource.get("resources", {}).values():
        yield from method_ids(inner)


def test_every_note_ends_with_its_probe() -> None:
    """The probe names an operation, a method by its id in the discovery document or the
    token request, in a code span, and a recording of it."""
    operations = {TOKEN_REQUEST, *method_ids(json.loads(DISCOVERY.read_text(encoding="utf-8")))}
    found = notes()
    assert found
    for heading, paragraphs in found.items():
        probe = paragraphs[-1]
        assert re.match(r"(?:Probe|Observed): 20\d\d-\d\d-\d\d\b", probe), heading
        assert operations & set(SPAN.findall(probe)), heading
        assert SAMPLE.search(probe), heading


def test_every_sample_a_probe_names_was_taken_on_a_date_it_gives() -> None:
    """A recording's day, from its ``recorded_at``, is a date of the probe that names it."""
    found = notes()
    assert found
    for heading, paragraphs in found.items():
        probe = paragraphs[-1]
        dates = DATE.findall(probe)
        for path in SAMPLE.findall(probe):
            recorded_at = json.loads((ROOT / path).read_text(encoding="utf-8"))["recorded_at"]
            assert recorded_at[:10] in dates, f"{heading}: {path}"


def test_no_recorded_answer_names_a_limit_in_a_header() -> None:
    """The note on the quota headers speaks of every recording: none carries ``Retry-After``
    or a header that names a limit, and none is the refusal of a spent quota. A recording
    that does, of a refusal above all, changes the note."""
    heading = "No recorded answer carries a quota header or a `Retry-After`"
    assert heading in notes()
    for path in sorted(FIXTURES.rglob("*.json")):
        response = json.loads(path.read_text(encoding="utf-8"))["response"]
        assert [name for name, _ in response["headers"] if LIMIT_HEADER.search(name)] == [], path
        assert response["status"] != 429, path
        assert "LimitExceeded" not in response["body"], path


def test_the_readme_lists_the_notes_among_its_documents() -> None:
    """The README lists the file among its documents, as it lists the snapshot's."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    documents = readme.split("\n## Documents\n", 1)[1].split("\n## ", 1)[0]
    observed = "https://github.com/xippios/sdk-google-mail/blob/main/docs/upstream/OBSERVED.md"
    assert f"({observed})" in documents


def test_no_dated_note_stands_outside_the_notes() -> None:
    """What Gmail was seen to answer stands once, in ``OBSERVED.md``, each note with its
    probe: the package's own text points to a note and dates no answer. A date there cites a
    record, the maintainer's decision or an ADR's amendment, or opens a value as shown. The
    tests are not read: each gives the day its recordings were taken, the provenance of what
    it replays."""
    found = [
        f"{path.relative_to(ROOT)}: {date}"
        for path in PACKAGE_TEXT
        for date in ANSWER_DATE.findall(
            CITED_DATE.sub("", " ".join(path.read_text(encoding="utf-8").split()))
        )
    ]
    assert found == []


def test_no_text_cites_evidence_outside_the_repository() -> None:
    """The package's own text and its tests cite a file that the repository holds, or a public
    record, where they cited the numbered findings of a document that it never held."""
    tests = sorted((ROOT / "tests").rglob("*.py"))
    found = [
        f"{path.relative_to(ROOT)}:{number}"
        for path in (*PACKAGE_TEXT, *tests)
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if OUTSIDE.search(line)
    ]
    assert found == []
