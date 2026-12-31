"""
Tests of the loading, the composition and the checks of records.

A clean consumer exercises every feature and reports nothing. Each other test plants one defect
and expects exactly the issue of its check, so that a missed issue and a false positive both fail.
"""

import json
from pathlib import Path

import pytest
import yaml

from onomasia.configuration import load_configuration
from onomasia.errors import ConfigurationError
from onomasia.issues import Severity, default_severities
from onomasia.service import check_records

CONFIGURATION = {
    "_schema": "onomasia:configuration@1",
    "records": {
        "glossaries": ["**/glossary*.yml"],
        "notations": ["**/notation*.yml"],
        "overlays": ["**/overlay*.yml"],
        "exclude": ["archive"],
    },
    "vocabulary": {
        "statuses": {
            "in-use": {"requires_replacement": False},
            "deprecated": {"requires_replacement": True},
        },
        "default_status": "in-use",
        "contexts": {"tone": ["formal", "informal"]},
        "relations": ["narrows"],
    },
}

BASE_GLOSSARY = {
    "_schema": "onomasia:glossary@1",
    "id": "base",
    "terms": {
        "curve": {"label": "curve", "gloss": "a one-dimensional set"},
        "closed-curve": {
            "label": "closed curve",
            "gloss": "a curve whose ends meet",
            "forms": ["closed curves", {"regex": "closed[- ]curves?"}],
            "alternatives": [{"label": "loop", "when": {"tone": ["informal"]}}],
            "relations": {"narrows": ["curve"]},
        },
    },
    "rules": {
        "vague-shape": {
            "forms": ["vague shape"],
            "replace_with": [{"term": "closed-curve"}, {"instruction": "name the shape"}],
            "reason": "too vague for this audience",
            "audiences": ["novice"],
        }
    },
}

PROJECT_GLOSSARY = {
    "_schema": "onomasia:glossary@1",
    "id": "project",
    "imports": [{"from": "base", "except": ["curve"]}, {"from": "base", "as": "b"}],
    "terms": {
        "old-name": {
            "label": "old name",
            "gloss": "a former name",
            "status": "deprecated",
            "superseded_by": "closed-curve",
        },
        "manifold": {
            "label": "manifold",
            "gloss": "a smooth set",
            "relations": {"narrows": ["b.curve"]},
        },
    },
}

NOTATION = {
    "_schema": "onomasia:notation@1",
    "id": "plane",
    "classes": {"matrix": {"template": "\\boldsymbol{{{base}}}", "gloss": "a matrix in bold"}},
    "entries": {
        "w-x": {"denotes": "plane:model.values", "base": "W", "class": "matrix", "entry": True},
        "lam": {"gloss": "a free parameter", "body": "\\lambda"},
    },
}

OVERLAY = {
    "_schema": "onomasia:overlay@1",
    "id": "variant",
    "overlays": "plane",
    "entries": {"w-x": {"base": "V"}},
}


def _consumer(
    tmp_path: Path, records: dict[str, object], configuration: dict | None = None
) -> Path:
    """Write a configuration and records under a root, returning the root."""
    (tmp_path / "onomasia.yml").write_text(
        yaml.safe_dump(configuration or CONFIGURATION), encoding="utf-8"
    )
    for relative, data in records.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        text = data if isinstance(data, str) else yaml.safe_dump(data, allow_unicode=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


def _issues(root: Path) -> list[tuple[str, str, str]]:
    """Run the check of the records, returning each issue as (check, resource, pointer)."""
    configuration = load_configuration(root, root / "onomasia.yml")
    return [(issue.check, issue.resource, issue.pointer) for issue in check_records(configuration)]


CLEAN = {
    "library/glossary-base.yml": BASE_GLOSSARY,
    "notes/p/glossary.yml": PROJECT_GLOSSARY,
    "notes/p/notation.yml": NOTATION,
    "notes/p/overlay-variant.yml": OVERLAY,
}


def test_clean_consumer_reports_nothing_but_its_undeclared_entry(tmp_path: Path) -> None:
    assert _issues(_consumer(tmp_path, CLEAN)) == [
        ("undeclared-entry", "notes/p/notation.yml", "/entries/lam")
    ]


def test_excluded_folder_is_not_read(tmp_path: Path) -> None:
    records = dict(CLEAN, **{"archive/glossary.yml": "not: [valid"})
    assert ("invalid-yaml", "archive/glossary.yml", "") not in _issues(_consumer(tmp_path, records))


def test_fields_of_the_consumer_and_described_forms_are_admitted(tmp_path: Path) -> None:
    glossary = yaml.safe_load(yaml.safe_dump(PROJECT_GLOSSARY))
    glossary["rules"] = {
        "no-curve": {
            "forms": [{"literal": "curves", "description": "the plural"}],
            "replace_with": [{"term": "manifold", "condition": "for a smooth set"}],
            "reason": "r",
            "exceptions": [{"regex": "curves? of", "description": "a construction"}],
            "metadata": {"origin": "a former checker"},
        }
    }
    notation = yaml.safe_load(yaml.safe_dump(NOTATION))
    notation["entries"]["lam"]["metadata"] = {"label": "a parameter", "space": "\\mathbb{R}"}
    records = dict(CLEAN, **{"notes/p/glossary.yml": glossary, "notes/p/notation.yml": notation})
    assert _issues(_consumer(tmp_path, records)) == [
        ("undeclared-entry", "notes/p/notation.yml", "/entries/lam")
    ]


def test_described_expression_reports_its_defect_at_its_pattern(tmp_path: Path) -> None:
    glossary = yaml.safe_load(yaml.safe_dump(PROJECT_GLOSSARY))
    glossary["terms"]["manifold"]["forms"] = [{"regex": "(?P<m>manifolds)", "description": "d"}]
    records = dict(CLEAN, **{"notes/p/glossary.yml": glossary})
    assert ("invalid-form", "notes/p/glossary.yml", "/terms/manifold/forms/0/regex") in _issues(
        _consumer(tmp_path, records)
    )


def _with(data: dict, path: list[str], value: object) -> dict:
    """Copy nested data, setting the value at a path of keys."""
    copy = yaml.safe_load(yaml.safe_dump(data))
    target = copy
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return copy


PLANTED = {
    "invalid-yaml": (
        {"notes/p/glossary.yml": "terms: [unclosed"},
        "notes/p/glossary.yml",
        "",
    ),
    "duplicate-key": (
        {"notes/p/glossary.yml": "_schema: x\n_schema: y\n"},
        "notes/p/glossary.yml",
        "",
    ),
    "unknown-format": (
        {"notes/p/glossary.yml": {"_schema": "other@1", "id": "x"}},
        "notes/p/glossary.yml",
        "/_schema",
    ),
    "wrong-format": ({"notes/p/glossary.yml": NOTATION}, "notes/p/glossary.yml", "/_schema"),
    "schema-violation": (
        {"notes/p/glossary.yml": _with(PROJECT_GLOSSARY, ["terms", "manifold", "gloss"], 3)},
        "notes/p/glossary.yml",
        "/terms/manifold/gloss",
    ),
    "duplicate-record": (
        {"notes/q/glossary.yml": _with(PROJECT_GLOSSARY, ["terms"], {})},
        "notes/q/glossary.yml",
        "/id",
    ),
    "unresolved-import": (
        {"notes/p/glossary.yml": _with(PROJECT_GLOSSARY, ["imports"], [{"from": "absent"}])},
        "notes/p/glossary.yml",
        "/imports/0/from",
    ),
    # The cycle closes at the import of base by project, where it is reported.
    "import-cycle": (
        {"library/glossary-base.yml": _with(BASE_GLOSSARY, ["imports"], [{"from": "project"}])},
        "notes/p/glossary.yml",
        "/imports/0/from",
    ),
    "import-conflict": (
        {
            "library/glossary-other.yml": {
                "_schema": "onomasia:glossary@1",
                "id": "other",
                "terms": {"curve": {"label": "bend", "gloss": "another curve"}},
            },
            "notes/p/glossary.yml": _with(
                PROJECT_GLOSSARY, ["imports"], [{"from": "base"}, {"from": "other"}]
            ),
        },
        "notes/p/glossary.yml",
        "/imports/1",
    ),
    "unresolved-import-entry": (
        {"notes/p/glossary.yml": _with(PROJECT_GLOSSARY, ["imports", 0, "except"], ["absent"])},
        "notes/p/glossary.yml",
        "/imports/0/except",
    ),
    "duplicate-alias": (
        {
            "notes/p/glossary.yml": _with(
                PROJECT_GLOSSARY,
                ["imports"],
                [{"from": "base", "as": "b"}, {"from": "base", "as": "b"}],
            )
        },
        "notes/p/glossary.yml",
        "/imports/1/as",
    ),
    "duplicate-entry": (
        {
            "notes/p/glossary.yml": _with(
                PROJECT_GLOSSARY, ["rules"], {"manifold": BASE_GLOSSARY["rules"]["vague-shape"]}
            )
        },
        "notes/p/glossary.yml",
        "/rules/manifold",
    ),
    "unresolved-reference": (
        {
            "notes/p/glossary.yml": _with(
                PROJECT_GLOSSARY, ["terms", "manifold", "relations", "narrows"], ["b.absent"]
            )
        },
        "notes/p/glossary.yml",
        "/terms/manifold/relations/narrows",
    ),
    "unknown-status": (
        {"notes/p/glossary.yml": _with(PROJECT_GLOSSARY, ["terms", "manifold", "status"], "draft")},
        "notes/p/glossary.yml",
        "/terms/manifold/status",
    ),
    "missing-replacement": (
        {
            "notes/p/glossary.yml": _with(
                PROJECT_GLOSSARY, ["terms", "manifold", "status"], "deprecated"
            )
        },
        "notes/p/glossary.yml",
        "/terms/manifold",
    ),
    "unknown-context": (
        {
            "library/glossary-base.yml": _with(
                BASE_GLOSSARY,
                ["terms", "closed-curve", "alternatives", 0, "when"],
                {"tone": ["casual"]},
            )
        },
        "library/glossary-base.yml",
        "/terms/closed-curve/alternatives/0/when/tone",
    ),
    "unknown-relation": (
        {
            "notes/p/glossary.yml": _with(
                PROJECT_GLOSSARY, ["terms", "manifold", "relations"], {"broadens": ["b.curve"]}
            )
        },
        "notes/p/glossary.yml",
        "/terms/manifold/relations/broadens",
    ),
    "form-collision": (
        {
            "notes/p/glossary.yml": _with(
                PROJECT_GLOSSARY, ["terms", "manifold", "forms"], ["Closed Curves"]
            )
        },
        "notes/p/glossary.yml",
        "/terms/manifold",
    ),
    "rule-shadows-term": (
        {
            "notes/p/glossary.yml": _with(
                PROJECT_GLOSSARY,
                ["rules"],
                {
                    "no-manifold": {
                        "forms": ["manifold"],
                        "replace_with": [{"instruction": "x"}],
                        "reason": "r",
                    }
                },
            )
        },
        "notes/p/glossary.yml",
        "/rules/no-manifold",
    ),
    "missing-body": (
        {"notes/p/notation.yml": _with(NOTATION, ["entries", "lam", "body"], None)},
        "notes/p/notation.yml",
        "/entries/lam",
    ),
    "ambiguous-body": (
        {"notes/p/notation.yml": _with(NOTATION, ["entries", "lam", "base"], "l")},
        "notes/p/notation.yml",
        "/entries/lam",
    ),
    "body-collision": (
        {"notes/p/notation.yml": _with(NOTATION, ["entries", "lam", "body"], "\\boldsymbol{W}")},
        "notes/p/notation.yml",
        "/entries/w-x",
    ),
    "unneeded-overload": (
        {"notes/p/notation.yml": _with(NOTATION, ["entries", "lam", "overloads"], ["w-x"])},
        "notes/p/notation.yml",
        "/entries/lam/overloads/0",
    ),
    "missing-gloss": (
        {"notes/p/notation.yml": _with(NOTATION, ["entries", "lam", "gloss"], None)},
        "notes/p/notation.yml",
        "/entries/lam",
    ),
    "gloss-with-target": (
        {"notes/p/notation.yml": _with(NOTATION, ["entries", "w-x", "gloss"], "the values")},
        "notes/p/notation.yml",
        "/entries/w-x/gloss",
    ),
    "unresolved-overlay": (
        {"notes/p/overlay-variant.yml": _with(OVERLAY, ["overlays"], "absent")},
        "notes/p/overlay-variant.yml",
        "/overlays",
    ),
    "unknown-override": (
        {"notes/p/overlay-variant.yml": _with(OVERLAY, ["entries"], {"absent": {"body": "x"}})},
        "notes/p/overlay-variant.yml",
        "/entries/absent",
    ),
    "template-without-placeholder": (
        {"notes/p/notation.yml": _with(NOTATION, ["classes", "matrix", "template"], "\\mathbf{W}")},
        "notes/p/notation.yml",
        "/classes/matrix/template",
    ),
}


def _without_none(data: object) -> object:
    """Drop the keys whose value is None, so that a planted None removes a field."""
    if isinstance(data, dict):
        return {key: _without_none(value) for key, value in data.items() if value is not None}
    if isinstance(data, list):
        return [_without_none(item) for item in data]
    return data


@pytest.mark.parametrize("check", sorted(PLANTED))
def test_planted_defect_is_reported(tmp_path: Path, check: str) -> None:
    records, resource, pointer = PLANTED[check]
    planted = dict(CLEAN, **{path: _without_none(data) for path, data in records.items()})
    assert (check, resource, pointer) in _issues(_consumer(tmp_path, planted))


def _glossary(identifier: str, terms: dict, imports: list | None = None) -> dict:
    """Write a glossary holding terms, each a label, and imports."""
    return {
        "_schema": "onomasia:glossary@1",
        "id": identifier,
        "imports": [{"from": source} for source in imports or []],
        "terms": {term: {"label": label, "gloss": "g"} for term, label in terms.items()},
    }


def test_collision_of_two_imports_is_reported_once_at_the_record_joining_them(
    tmp_path: Path,
) -> None:
    records = {
        "glossary-a.yml": _glossary("a", {"span": "span"}),
        "glossary-b.yml": _glossary("b", {"breadth": "span"}),
        "glossary-c.yml": _glossary("c", {}, ["a", "b"]),
        "glossary-d.yml": _glossary("d", {}, ["c"]),
    }
    assert _issues(_consumer(tmp_path, records)) == [
        ("form-collision", "glossary-c.yml", "/imports/1")
    ]


def test_collision_with_an_imported_term_is_reported_at_the_local_term(tmp_path: Path) -> None:
    records = {
        "glossary-a.yml": _glossary("a", {"span": "span"}),
        "glossary-c.yml": _glossary("c", {"breadth": "span"}, ["a"]),
    }
    assert _issues(_consumer(tmp_path, records)) == [
        ("form-collision", "glossary-c.yml", "/terms/breadth")
    ]


def test_template_of_an_overlay_causing_a_collision_is_reported_at_the_overlay(
    tmp_path: Path,
) -> None:
    notation = _with(NOTATION, ["entries", "lam", "body"], "\\mathbf{W}")
    overlay = {
        "_schema": "onomasia:overlay@1",
        "id": "sketch",
        "overlays": "plane",
        "classes": {"matrix": {"template": "\\mathbf{{{base}}}"}},
    }
    records = dict(CLEAN, **{"notes/p/notation.yml": notation, "overlay.yml": overlay})
    collisions = [
        issue for issue in _issues(_consumer(tmp_path, records)) if issue[0] != "undeclared-entry"
    ]
    assert collisions == [("body-collision", "overlay.yml", "/overlays")]


def _overloading(**entries: dict) -> dict:
    """Copy the notation, its entry lam printing the body of w-x, and add entries."""
    notation = _with(NOTATION, ["entries", "lam", "body"], "\\boldsymbol{W}")
    notation["entries"].update(entries)
    return notation


def _collisions(tmp_path: Path, notation: dict) -> list[tuple[str, str, str]]:
    """Return the issues of a consumer holding a notation, its undeclared entries left aside."""
    records = dict(CLEAN, **{"notes/p/notation.yml": notation})
    return [
        issue for issue in _issues(_consumer(tmp_path, records)) if issue[0] != "undeclared-entry"
    ]


def test_declared_overload_admits_a_shared_body(tmp_path: Path) -> None:
    notation = _overloading()
    notation["entries"]["lam"]["overloads"] = ["w-x"]
    assert _collisions(tmp_path, notation) == []


def test_overload_with_one_entry_leaves_a_third_entry_colliding(tmp_path: Path) -> None:
    third = {"gloss": "g", "body": "\\boldsymbol{W}", "overloads": ["w-x"]}
    notation = _overloading(v=third)
    notation["entries"]["lam"]["overloads"] = ["w-x"]
    assert _collisions(tmp_path, notation) == [
        ("body-collision", "notes/p/notation.yml", "/entries/v")
    ]


def test_overload_naming_no_entry_is_unresolved(tmp_path: Path) -> None:
    notation = _with(NOTATION, ["entries", "lam", "overloads"], ["absent"])
    assert _collisions(tmp_path, notation) == [
        ("unresolved-reference", "notes/p/notation.yml", "/entries/lam/overloads/0")
    ]


def test_consumer_turns_a_check_off(tmp_path: Path) -> None:
    configuration = dict(CONFIGURATION, checks={"undeclared-entry": "off"})
    assert _issues(_consumer(tmp_path, CLEAN, configuration)) == []


def test_bare_off_turns_a_check_off(tmp_path: Path) -> None:
    root = _consumer(tmp_path, CLEAN)
    text = (root / "onomasia.yml").read_text(encoding="utf-8")
    (root / "onomasia.yml").write_text(
        text + "checks:\n  undeclared-entry: off\n", encoding="utf-8"
    )
    assert _issues(root) == []


def test_overlay_changes_only_bodies_and_classes(tmp_path: Path) -> None:
    overlay = _with(OVERLAY, ["entries", "w-x"], {"name": "V"})
    issues = _issues(_consumer(tmp_path, dict(CLEAN, **{"notes/p/overlay-variant.yml": overlay})))
    assert ("schema-violation", "notes/p/overlay-variant.yml", "/entries/w-x") in issues


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"_schema": "onomasia:configuration@2"}, "_schema"),
        ({"schema_version": 1}, "schema_version: retired; write _schema"),
        ({"checks": {"absent-check": "off"}}, "absent-check: unknown key"),
        ({"checks": {"form-collision": "loud"}}, "expected error, warning or off"),
        ({"records": {"lexicons": ["*.yml"]}}, "records.lexicons: unknown key"),
        (
            {
                "build": {
                    "outputs": [{"product": "term-table", "glossary": "base", "path": "t.yml"}]
                }
            },
            "build.outputs.0.product: term-table is removed; delete this output",
        ),
        (
            {"build": {"outputs": [{"product": "absent", "notations": [], "path": "t.yml"}]}},
            "build.outputs.0.product: expected one of macro-table, macro-lookup, latex-package",
        ),
    ],
)
def test_invalid_configuration_is_rejected(tmp_path: Path, change: dict, message: str) -> None:
    root = _consumer(tmp_path, {}, dict(CONFIGURATION, **change))
    with pytest.raises(ConfigurationError, match=message):
        load_configuration(root, root / "onomasia.yml")


def test_default_severities_cover_every_check() -> None:
    assert all(isinstance(severity, Severity) for severity in default_severities().values())


def test_a_consumer_supplies_records_through_its_own_source(tmp_path: Path) -> None:
    """The port admits a source other than files, such as records held in memory."""
    from onomasia import RawDocument, RecordKind, default_configuration

    class InMemory:
        def documents(self):  # type: ignore[no-untyped-def]
            text = yaml.safe_dump(_without_none(_with(NOTATION, ["entries", "lam", "gloss"], None)))
            yield RawDocument("memory/notation.yml", text, RecordKind.NOTATION)

    issues = check_records(default_configuration(tmp_path), InMemory())
    assert [(issue.check, issue.pointer) for issue in issues] == [("missing-gloss", "/entries/lam")]


def test_cli_exits_with_the_status_of_the_issues(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from onomasia.cli import app

    root = _consumer(tmp_path, CLEAN)
    assert CliRunner().invoke(app, ["check", "--root", str(root)]).exit_code == 0
    planted = dict(CLEAN, **{"notes/p/glossary.yml": "terms: [unclosed"})
    result = CliRunner().invoke(app, ["check", "--root", str(_consumer(tmp_path, planted))])
    assert result.exit_code == 1 and "invalid-yaml" in result.output
    missing = CliRunner().invoke(app, ["check", "--root", str(tmp_path / "absent")])
    assert missing.exit_code == 2


def test_the_log_file_of_a_stopped_check_holds_the_canonical_text(tmp_path: Path) -> None:
    """The file of a check that cannot start holds the text that the writer gives its log.

    The expected text comes from the writer, from the reason of the stop alone: a text read back
    from the file would keep any order of its members.
    """
    from typer.testing import CliRunner

    from elenchos_profile import log_text

    from onomasia.cli import app
    from onomasia.findings import sarif_log

    output = tmp_path / "logs" / "check.sarif"
    arguments = [
        "check",
        "--root",
        str(tmp_path / "absent"),
        "--format",
        "sarif",
        "-o",
        str(output),
    ]
    assert CliRunner().invoke(app, arguments).exit_code == 2
    (notification,) = json.loads(output.read_text(encoding="utf-8"))["runs"][0]["invocations"][0][
        "toolExecutionNotifications"
    ]
    expected = log_text(sarif_log([], notification["message"]["text"]))
    assert output.read_bytes() == expected.encode("utf-8")


def test_cli_writes_a_findings_log_in_the_profile(tmp_path: Path) -> None:
    """With `--format sarif`, both commands write a log that the profile of Elenchos admits, and a
    command that cannot start writes a failed run."""
    from typer.testing import CliRunner

    from elenchos_profile import identities, violations

    from onomasia.cli import app

    planted = dict(CLEAN, **{"notes/p/glossary.yml": "terms: [unclosed"})
    root = _consumer(tmp_path, planted)
    for command in ("check", "build"):
        output = tmp_path / "logs" / f"{command}.sarif"
        arguments = [command, "--root", str(root), "--format", "sarif", "--output", str(output)]
        assert CliRunner().invoke(app, arguments).exit_code == 1
        log = json.loads(output.read_text(encoding="utf-8"))
        assert violations(log) == []
        assert "onomasia|invalid-yaml|path:notes/p/glossary.yml" in identities(log)
    stopped = tmp_path / "logs" / "stopped.sarif"
    arguments = [
        "check",
        "--root",
        str(tmp_path / "absent"),
        "--format",
        "sarif",
        "-o",
        str(stopped),
    ]
    assert CliRunner().invoke(app, arguments).exit_code == 2
    log = json.loads(stopped.read_text(encoding="utf-8"))
    assert violations(log) == [] and "results" not in log["runs"][0]
