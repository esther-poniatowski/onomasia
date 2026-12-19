"""
Tests of the checks of texts against the glossaries, the notations and the audiences bound to them.

One consumer binds its notes through the index of their folder, resolved by Anagraphe, and one
note writes every construct that a check reports, one or two per line. Each planted defect of a
record or a binding expects exactly the issue of its check.
"""

from pathlib import Path

import pytest
import yaml

from onomasia.configuration import load_configuration
from onomasia.errors import ConfigurationError
from onomasia.service import check_records

ANAGRAPHE = {
    "_schema": "anagraphe:configuration@3",
    "bindings": {
        "index": "_index.md",
        "roles": {
            "onomasia.glossary": {"key": "glossary"},
            "onomasia.notation": {"key": "notation"},
            "onomasia.audiences": {"key": "audiences"},
        },
    },
}

CONFIGURATION = {
    "_schema": "onomasia:configuration@1",
    "records": {
        "glossaries": ["records/*.glossary.yml"],
        "notations": ["records/*.notation.yml"],
    },
    "texts": {"anagraphe": "anagraphe.yml", "paths": ["notes/**/*.md"]},
    "checks": {"undeclared-entry": "off"},
}


def _rule(forms: list[str], **fields: object) -> dict:
    """Write a lexical rule forbidding forms, with an instruction as its replacement."""
    return {"forms": forms, "replace_with": [{"instruction": "rephrase"}], "reason": "r", **fields}


GLOSSARY = {
    "_schema": "onomasia:glossary@1",
    "id": "base",
    "terms": {
        "span": {"label": "span", "gloss": "g", "frames": ["~ of {segment|circle} [in {}]"]},
        "segment": {"label": "segment", "gloss": "g"},
        "circle": {"label": "circle", "gloss": "g"},
        "old-word": {
            "label": "oldword",
            "gloss": "g",
            "status": "superseded",
            "superseded_by": "span",
        },
        "draft-word": {"label": "draftword", "gloss": "g", "status": "candidate"},
    },
    "rules": {
        "no-region": _rule(["region"], exceptions=["feasible region"]),
        "novice-only": _rule(["vague shape"], audiences=["novice"]),
        "expert-only": _rule(["field"], audiences=["expert"]),
        "soft": _rule(["cluster"], severity="warning"),
        "draft-rule": _rule(["proposedban"], status="candidate"),
        "retired-rule": _rule(["retired"], status="superseded"),
    },
}

NOTATION = {
    "_schema": "onomasia:notation@1",
    "id": "base",
    "classes": {"matrix": {"template": "\\boldsymbol{{{base}}}"}},
    "entries": {
        "w": {"gloss": "g", "base": "W", "class": "matrix", "name": "Wm"},
        "old-x": {
            "gloss": "g",
            "body": "x_{\\mathrm{old}}",
            "status": "superseded",
            "superseded_by": "w",
        },
    },
}

NOTE = """---
title: a
---
The span of the segment in R2 is stable.
The span drifts.
A feasible region differs from a region.
The vague shape of the span of a circle.
A field and a cluster.
An oldword, a draftword, a proposedban, a retired form.
A `region` in code and $region$ in mathematics.
Math: $\\onooldX + \\Wm + \\onomissing + \\boldsymbol{W}$.
"""

FILES: dict[str, object] = {
    "anagraphe.yml": ANAGRAPHE,
    "onomasia.yml": CONFIGURATION,
    "records/base.glossary.yml": GLOSSARY,
    "records/base.notation.yml": NOTATION,
    "notes/_index.md": "---\nglossary: base\nnotation: base\naudiences: [novice]\n---\n# Notes\n",
    "notes/a.md": NOTE,
}

TEXT_CHECKS = {
    "forbidden-form",
    "frame-mismatch",
    "term-status",
    "entry-status",
    "unknown-macro",
    "raw-printed-form",
}
"""Checks reported by the clean consumer itself, so that its test shows them firing."""


def _consumer(root: Path, files: dict[str, object] | None = None) -> Path:
    """Write the consumer, with some files replaced."""
    for relative, content in {**FILES, **(files or {})}.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            text = content if isinstance(content, str) else yaml.safe_dump(content)
            path.write_text(text, encoding="utf-8")
    return root


def _issues(root: Path) -> list[tuple[str, int | None, str, str, str]]:
    """Return each issue as (resource, line, check, severity, pointer)."""
    configuration = load_configuration(root, root / "onomasia.yml")
    return [
        (issue.resource, issue.line, issue.check, issue.severity.value, issue.pointer)
        for issue in check_records(configuration)
    ]


def test_note_reports_each_construct_at_its_line(tmp_path: Path) -> None:
    issues = [issue[1:4] for issue in _issues(_consumer(tmp_path)) if issue[0] == "notes/a.md"]
    assert sorted(issues) == [
        (5, "frame-mismatch", "warning"),
        (6, "forbidden-form", "error"),
        (7, "forbidden-form", "error"),
        (8, "forbidden-form", "warning"),
        (9, "forbidden-form", "warning"),
        (9, "term-status", "error"),
        (9, "term-status", "warning"),
        (11, "entry-status", "error"),
        (11, "raw-printed-form", "warning"),
        (11, "unknown-macro", "error"),
    ]


def test_note_without_binding_is_not_checked(tmp_path: Path) -> None:
    root = _consumer(tmp_path, {"notes/_index.md": "# Notes\n"})
    assert [issue for issue in _issues(root) if issue[0] == "notes/a.md"] == []


def test_scope_table_extends_the_audiences_of_a_text(tmp_path: Path) -> None:
    table = {
        "_schema": "onomasia:scope-table@1",
        "sources": [],
        "audiences": {"novice": {"ancestors": ["expert"], "descendants": []}},
    }
    configuration = {
        **CONFIGURATION,
        "texts": {**CONFIGURATION["texts"], "scope_table": "scope.yml"},
    }
    root = _consumer(tmp_path, {"scope.yml": table, "onomasia.yml": configuration})
    lines = [issue[1] for issue in _issues(root) if issue[2] == "forbidden-form"]
    assert lines.count(8) == 2


def _unknown_audiences(root: Path) -> list[tuple]:
    """Return each issue on an unknown audience, as its resource, its severity and its pointer."""
    issues = [issue for issue in _issues(root) if issue[2] == "unknown-audience"]
    return [(resource, severity, pointer) for resource, _, _, severity, pointer in issues]


def _scoped(*audiences: str, invalid: tuple[str, ...] = ()) -> dict[str, object]:
    """Return a scope table listing audiences, with the configuration that names the table."""
    rows: dict[str, object] = {name: {"ancestors": [], "descendants": []} for name in audiences}
    rows.update({name: {"ancestors": "none"} for name in invalid})
    table = {"_schema": "onomasia:scope-table@1", "sources": [], "audiences": rows}
    texts = {**CONFIGURATION["texts"], "scope_table": "scope.yml"}
    return {"scope.yml": table, "onomasia.yml": {**CONFIGURATION, "texts": texts}}


def test_audience_absent_from_the_scope_table_is_a_warning(tmp_path: Path) -> None:
    """The index declares the audience of several notes, and is reported once."""
    files = {**_scoped("expert"), "notes/b.md": "# B\n"}
    root = _consumer(tmp_path, files)
    assert _unknown_audiences(root) == [("notes/_index.md", "warning", "/audiences")]


def test_audience_of_a_text_without_record_is_checked(tmp_path: Path) -> None:
    """A text bound to no glossary and no notation still declares its audiences."""
    files = {
        **_scoped("novice"),
        "notes/_index.md": "# Notes\n",
        "notes/b.md": "---\naudiences: [novice, ghost]\n---\n# B\n",
    }
    assert _unknown_audiences(_consumer(tmp_path, files)) == [
        ("notes/b.md", "warning", "/audiences")
    ]


def test_listed_audience_passes(tmp_path: Path) -> None:
    assert _unknown_audiences(_consumer(tmp_path, _scoped("novice"))) == []


def test_invalid_row_of_the_scope_table_still_lists_its_audience(tmp_path: Path) -> None:
    """The row is reported at the table, and the texts naming its audience are not."""
    root = _consumer(tmp_path, _scoped("expert", invalid=("novice",)))
    assert _unknown_audiences(root) == []
    assert "invalid-item" in {issue[2] for issue in _issues(root)}


def test_audiences_are_not_checked_without_a_scope_table(tmp_path: Path) -> None:
    assert _unknown_audiences(_consumer(tmp_path)) == []


@pytest.mark.parametrize(
    ("frame", "text", "admitted"),
    [
        ("[the] ~", "The span rises.", True),
        ("~ of {}", "The span of noise.", True),
        ("~ of {segment}", "The span of the noisy segment.", False),
        ("~ of {segment}", "The span of\nthe segment.", True),
        ("~ of {segment}", "The span of\n\nthe segment.", False),
    ],
)
def test_frame_admits_its_constructions(
    tmp_path: Path, frame: str, text: str, admitted: bool
) -> None:
    glossary = yaml.safe_load(yaml.safe_dump(GLOSSARY))
    glossary["terms"]["span"]["frames"] = [frame]
    root = _consumer(tmp_path, {"records/base.glossary.yml": glossary, "notes/a.md": text})
    mismatches = [issue for issue in _issues(root) if issue[2] == "frame-mismatch"]
    assert (mismatches == []) is admitted


def _glossary(**terms: object) -> dict:
    """Copy the glossary, replacing or adding terms."""
    copy = yaml.safe_load(yaml.safe_dump(GLOSSARY))
    copy["terms"].update(terms)
    return copy


PLANTED = {
    "invalid-frame": (
        {
            "records/base.glossary.yml": _glossary(
                twice={"label": "twice", "gloss": "g", "frames": ["~ ~"]}
            )
        },
        ("records/base.glossary.yml", None, "invalid-frame", "error", "/terms/twice/frames/0"),
    ),
    "invalid-form": (
        {
            "records/base.glossary.yml": _glossary(
                flag={"label": "flag", "gloss": "g", "forms": [{"regex": "(?P<t>flag)"}]}
            )
        },
        ("records/base.glossary.yml", None, "invalid-form", "error", "/terms/flag/forms/0/regex"),
    ),
    "unresolved-text-binding": (
        {"notes/_index.md": "---\nglossary: absent\n---\n# Notes\n"},
        ("notes/_index.md", None, "unresolved-text-binding", "error", "/glossary"),
    ),
    "unknown-audience": (
        _scoped("expert"),
        ("notes/_index.md", None, "unknown-audience", "warning", "/audiences"),
    ),
    "unreadable-text": (
        {"notes/b.md": b"\xff\xfe not utf-8"},
        ("notes/b.md", None, "unreadable-text", "error", ""),
    ),
}


@pytest.mark.parametrize("check", sorted(PLANTED))
def test_planted_defect_is_reported(tmp_path: Path, check: str) -> None:
    files, expected = PLANTED[check]
    assert expected in _issues(_consumer(tmp_path, files))


def test_frame_naming_an_absent_term_is_reported(tmp_path: Path) -> None:
    glossary = _glossary(gap={"label": "gap", "gloss": "g", "frames": ["~ of {absent}"]})
    root = _consumer(tmp_path, {"records/base.glossary.yml": glossary})
    assert (
        "records/base.glossary.yml",
        None,
        "invalid-frame",
        "error",
        "/terms/gap/frames/0",
    ) in _issues(root)


def _messages(root: Path) -> list[str]:
    """Return the message of each issue of the texts, in order."""
    configuration = load_configuration(root, root / "onomasia.yml")
    return [issue.message for issue in check_records(configuration) if issue.line is not None]


def test_messages_name_the_replacements(tmp_path: Path) -> None:
    messages = _messages(_consumer(tmp_path))
    assert any("'oldword' is the term old-word" in m and m.endswith("write span") for m in messages)
    assert any(
        m.startswith("\\onooldX prints the entry old-x") and m.endswith("write \\Wm")
        for m in messages
    )
    assert any(
        "'region' is forbidden by no-region" in m and "write rephrase" in m for m in messages
    )


def test_described_forms_match_and_conditions_reach_the_advice(tmp_path: Path) -> None:
    glossary = yaml.safe_load(yaml.safe_dump(GLOSSARY))
    glossary["rules"] = {
        "no-curve": {
            "forms": [{"literal": "closed curve", "description": "the compound"}],
            "replace_with": [
                {"term": "span", "condition": "in the sense of an extent"},
                {"instruction": "write edge profile", "condition": "for a profile"},
            ],
            "reason": "r",
            "exceptions": [
                {"literal": "closed curve shape", "description": "the shape of a figure"},
                {"regex": "closed curves? of R2", "description": "a recorded curve"},
            ],
        }
    }
    text = "A closed curve.\nA closed curve shape.\nA closed curve of R2.\n"
    root = _consumer(tmp_path, {"records/base.glossary.yml": glossary, "notes/a.md": text})
    found = [m for m in _messages(root) if "forbidden by no-curve" in m]
    assert len(found) == 1
    assert "write span (in the sense of an extent) or write edge profile (for a profile)" in (
        found[0]
    )


def _text(tmp_path: Path, text: str, **glossary_terms: object) -> list[tuple[int | None, str]]:
    """Check one note against the glossary, terms replaced or added, returning (line, check)."""
    files: dict[str, object] = {"notes/a.md": text}
    if glossary_terms:
        files["records/base.glossary.yml"] = _glossary(**glossary_terms)
    return [
        (issue[1], issue[2])
        for issue in _issues(_consumer(tmp_path, files))
        if issue[0] == "notes/a.md"
    ]


@pytest.mark.parametrize(
    ("text", "reported"),
    [
        ("A closed curve.", True),
        ("A closed\ncurve.", True),
        ("> [!NOTE] Title\n> a closed\n> curve\n", True),
        ("A closed $x$ curve.", False),
        ("A closed `x` curve.", False),
        ("A closed-curve shape.", False),
        ("A closed\u00a0curve.", True),
        ("See [[closed curve]].", True),
        ("See [[notes|closed curve]] and [x](closed curve).", True),
        ("See [x](<closed curve>).", False),
    ],
)
def test_form_matches_in_prose_only(tmp_path: Path, text: str, reported: bool) -> None:
    glossary = yaml.safe_load(yaml.safe_dump(GLOSSARY))
    glossary["rules"] = {"no-curve": _rule(["closed curve"])}
    root = _consumer(tmp_path, {"records/base.glossary.yml": glossary, "notes/a.md": text})
    found = [issue for issue in _issues(root) if issue[2] == "forbidden-form"]
    assert bool(found) is reported


def test_callout_marker_is_no_prose(tmp_path: Path) -> None:
    glossary = yaml.safe_load(yaml.safe_dump(GLOSSARY))
    glossary["rules"] = {"no-note": _rule(["note"])}
    text = "> [!note]- Title\n> body\n\nA note.\n"
    root = _consumer(tmp_path, {"records/base.glossary.yml": glossary, "notes/a.md": text})
    assert [issue[1] for issue in _issues(root) if issue[2] == "forbidden-form"] == [4]


def test_scoped_rule_binds_no_text_without_audiences(tmp_path: Path) -> None:
    index = "---\nglossary: base\nnotation: base\n---\n"
    root = _consumer(tmp_path, {"notes/_index.md": index, "notes/a.md": "The vague shape.\n"})
    assert [issue for issue in _issues(root) if issue[2] == "forbidden-form"] == []


@pytest.mark.parametrize(
    ("rule", "text", "count"),
    [
        (_rule(["Span"], case_sensitive=True), "span and Span.", 1),
        (_rule([{"regex": "spans?"}]), "Span and spans.", 2),
        (
            _rule(["cluster"], exceptions=[{"regex": "(?i)cluster code"}]),
            "A Cluster code.",
            0,
        ),
    ],
)
def test_rule_matches_its_case_and_its_expressions(
    tmp_path: Path, rule: dict, text: str, count: int
) -> None:
    glossary = yaml.safe_load(yaml.safe_dump(GLOSSARY))
    glossary["rules"] = {"probe": rule}
    root = _consumer(tmp_path, {"records/base.glossary.yml": glossary, "notes/a.md": text})
    assert len([issue for issue in _issues(root) if issue[2] == "forbidden-form"]) == count


def test_expression_matching_the_empty_string_is_rejected_and_not_matched(tmp_path: Path) -> None:
    glossary = yaml.safe_load(yaml.safe_dump(GLOSSARY))
    glossary["rules"] = {"probe": _rule([{"regex": "x*"}])}
    root = _consumer(tmp_path, {"records/base.glossary.yml": glossary, "notes/a.md": "Text.\n"})
    checks = [issue[2] for issue in _issues(root)]
    assert "invalid-form" in checks and "forbidden-form" not in checks


@pytest.mark.parametrize(
    ("frames", "forms", "text", "mismatches"),
    [
        (["broad ~"], [], "Broad span rises.", 0),
        (["[the] ~ of {}"], [], "the span of the span of noise.", 0),
        (["{} ~"], [], "segment span span.", 0),
        (["~ of {}"], ["span field"], "The span field of noise.", 0),
        (["~ of {}"], [], "The span of the.", 1),
        (["~ ~"], [], "The span rises.", 0),
        (["~ of {segment} [[in] {}]"], [], "The span of the segment in R2.", 0),
    ],
)
def test_frames_admit_their_constructions(
    tmp_path: Path, frames: list[str], forms: list[str], text: str, mismatches: int
) -> None:
    term = {"label": "span", "gloss": "g", "frames": frames, "forms": forms}
    found = _text(tmp_path, text, span=term)
    assert len([check for _, check in found if check == "frame-mismatch"]) == mismatches


def test_slot_term_keeps_its_own_case(tmp_path: Path) -> None:
    span = {"label": "span", "gloss": "g", "frames": ["~ of {segment}"]}
    term = {"label": "Segment", "gloss": "g", "case_sensitive": True}
    found = _text(
        tmp_path, "The SPAN of the segment. The span of Segment.", span=span, segment=term
    )
    assert [check for _, check in found if check == "frame-mismatch"] == ["frame-mismatch"]


def test_unbalanced_brace_of_a_frame_is_reported(tmp_path: Path) -> None:
    glossary = _glossary(span={"label": "span", "gloss": "g", "frames": ["~ of {segment"]})
    root = _consumer(tmp_path, {"records/base.glossary.yml": glossary})
    assert (
        "records/base.glossary.yml",
        None,
        "invalid-frame",
        "error",
        "/terms/span/frames/0",
    ) in _issues(root)


def _notation(**entries: object) -> dict:
    """Copy the notation, replacing or adding entries."""
    copy = yaml.safe_load(yaml.safe_dump(NOTATION))
    copy["entries"].update(entries)
    return copy


def test_raw_bodies_report_the_longest_body_and_every_overload(tmp_path: Path) -> None:
    notation = _notation(
        wt={"gloss": "g", "body": "\\boldsymbol{W}_t", "name": "Wt"},
        mean={"gloss": "g", "body": "\\mu", "name": "mean", "overloads": ["measure"]},
        measure={"gloss": "g", "body": "\\mu", "name": "measure"},
        old={
            "gloss": "g",
            "body": "\\theta",
            "name": "oldtheta",
            "status": "superseded",
            "superseded_by": "w",
        },
    )
    text = "Math: $\\boldsymbol{W}_t + \\mu + \\theta$.\n"
    root = _consumer(tmp_path, {"records/base.notation.yml": notation, "notes/a.md": text})
    messages = [m for m in _messages(root) if "printed form" in m]
    assert messages == [
        "'\\boldsymbol{W}_t' is the printed form of the macro \\Wt; call it",
        "'\\mu' is the printed form of the macro \\mean or \\measure; call it",
    ]


def test_raw_body_of_a_reported_entry_is_reported_with_its_replacement(tmp_path: Path) -> None:
    notation = _notation(
        old={
            "gloss": "g",
            "body": "s_k",
            "name": "oldS",
            "status": "superseded",
            "superseded_by": "w",
        },
    )
    text = "Math: $x_{\\mathrm{old}} + s_k + \\cos_k$.\n"
    root = _consumer(tmp_path, {"records/base.notation.yml": notation, "notes/a.md": text})
    assert [m for m in _messages(root) if "prints the entry" in m] == [
        "'x_{\\mathrm{old}}' prints the entry old-x of status superseded; write \\Wm, "
        "printing '\\boldsymbol{W}'",
        "'s_k' prints the entry old of status superseded; write \\Wm, printing '\\boldsymbol{W}'",
    ]


def test_exception_reads_masked_mathematics_as_its_placeholder(tmp_path: Path) -> None:
    glossary = yaml.safe_load(yaml.safe_dump(GLOSSARY))
    glossary["rules"] = {
        "no-cluster": _rule(
            ["cluster"],
            exceptions=[{"regex": "cluster \\x00+", "description": "a named cluster"}],
        )
    }
    text = "The cluster $p$ grows.\nA cluster grows.\n"
    root = _consumer(tmp_path, {"records/base.glossary.yml": glossary, "notes/a.md": text})
    found = [issue[1] for issue in _issues(root) if issue[2] == "forbidden-form"]
    assert found == [2]


@pytest.mark.parametrize(
    ("texts", "message"),
    [
        ({"masked": ["code"]}, "unknown kinds"),
        ({"paths": ["../elsewhere/*.md"]}, "leaves the root"),
        ({"scope_table": "absent.yml"}, "names no file"),
    ],
)
def test_invalid_texts_section_is_rejected(tmp_path: Path, texts: dict, message: str) -> None:
    configuration = {**CONFIGURATION, "texts": {**CONFIGURATION["texts"], **texts}}
    root = _consumer(tmp_path, {"onomasia.yml": configuration})
    with pytest.raises(ConfigurationError, match=message):
        load_configuration(root, root / "onomasia.yml")


def test_status_declares_its_effect_on_texts(tmp_path: Path) -> None:
    vocabulary = {
        "statuses": {
            "in-use": {"requires_replacement": False},
            "superseded": {
                "requires_replacement": True,
                "in_texts": {"term": "warning", "rule": "off"},
            },
            "candidate": {
                "requires_replacement": False,
                "in_texts": {"term": "off", "rule": "error"},
            },
        },
        "default_status": "in-use",
        "contexts": {},
        "relations": [],
    }
    root = _consumer(tmp_path, {"onomasia.yml": {**CONFIGURATION, "vocabulary": vocabulary}})
    found = sorted(
        (issue[1], issue[2], issue[3])
        for issue in _issues(root)
        if issue[0] == "notes/a.md" and issue[1] == 9
    )
    assert found == [(9, "forbidden-form", "error"), (9, "term-status", "warning")]


def test_invalid_severity_in_texts_is_rejected(tmp_path: Path) -> None:
    vocabulary = {
        "statuses": {"in-use": {"requires_replacement": False, "in_texts": {"term": "loud"}}},
        "default_status": "in-use",
        "contexts": {},
        "relations": [],
    }
    root = _consumer(tmp_path, {"onomasia.yml": {**CONFIGURATION, "vocabulary": vocabulary}})
    with pytest.raises(ConfigurationError, match="expected error, warning or off"):
        load_configuration(root, root / "onomasia.yml")


def test_note_issues_carry_a_typed_locus_and_their_matched_form(tmp_path: Path) -> None:
    """A defect in a text names the glossary or the notation of its entry, and the form matched,
    so that the findings log gives it an identity independent of its line."""
    from elenchos.profile import identities, violations

    from onomasia.findings import sarif_log

    root = _consumer(tmp_path)
    issues = [
        issue
        for issue in check_records(load_configuration(root, root / "onomasia.yml"))
        if issue.resource == "notes/a.md"
    ]
    kinds = {issue.check: issue.locus.partition(":")[0] for issue in issues}
    assert kinds == {
        "frame-mismatch": "term",
        "forbidden-form": "term",
        "term-status": "term",
        "entry-status": "symbol",
        "raw-printed-form": "symbol",
        "unknown-macro": "",
    }
    assert all(issue.discriminator for issue in issues)
    assert violations(sarif_log(issues)) == []
