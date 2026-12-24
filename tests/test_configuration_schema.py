"""
Tests that the published schema of the configuration and its parser agree.

The schema `configuration.v1.schema.yml` states the format `onomasia:configuration@1`, which the
parser of `onomasia.configuration` reads. Each case changes one valid configuration, and both
readers give the same verdict on it. The verdicts derive from the parser, whose error must name
the key of the case, so that no case is rejected for another reason. The cases that the schema
accepts and the parser rejects list the constraints that the schema does not state.
"""

from collections.abc import Iterator, Mapping
import datetime
from importlib import resources
from pathlib import Path

import merismos
import pytest
import yaml

from onomasia.configuration import Configuration, Product, default_configuration, load_configuration
from onomasia.errors import ConfigurationError
from onomasia.issues import Severity, default_severities, packaged_defaults
from onomasia.records.model import RecordKind
from onomasia.records.validation import SchemaValidator

SCHEMA = "configuration.v1.schema.yml"
"""Identifier of the schema of the configuration, and name of its file."""

type Change = Mapping[str, object]
"""Sections replacing those of the base."""

type Case = tuple[str, Change, str]
"""Name of a case, its change, and a part of the message of the parser."""

FILES = ("anagraphe.yml", "scope.yml")
"""Files named by the configurations under `texts`, which the parser requires to exist."""

ROLE = {"requires_replacement": False}
VOCABULARY = {"statuses": {"in-use": ROLE}, "default_status": "in-use", "relations": ["narrows"]}
DIGITS = ["Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"]
TYPOGRAPHY = {
    "base_placeholder": "{{base}}",
    "macro_prefix": "ono",
    "digit_names": DIGITS,
    "maximum_parameters": 9,
}
OUTPUT = {"product": "macro-table", "path": "build/table.yml", "notations": ["base"]}
TEXTS = {"anagraphe": "anagraphe.yml", "paths": ["**/*.md"]}

BASE: dict[str, object] = {
    "_schema": "onomasia:configuration@1",
    "records": {"glossaries": ["**/glossary.yml"]},
    "vocabulary": VOCABULARY,
    "typography": TYPOGRAPHY,
    "build": {"denotes_targets": ["build/targets.yml"], "outputs": [OUTPUT]},
    "checks": {"form-collision": "warning"},
    "texts": TEXTS,
    "imports": {"depth": 2},
}
"""Valid configuration declaring every section, from which each case changes one section."""

SECTIONS = [key for key in BASE if key != "_schema"]


def _without(mapping: Mapping[str, object], key: str) -> dict[str, object]:
    return {name: value for name, value in mapping.items() if name != key}


def _status(**role: object) -> dict[str, object]:
    """Vocabulary whose only status has the given behaviour."""
    return {"vocabulary": {**VOCABULARY, "statuses": {"in-use": role}}}


def _in_texts(effect: object) -> dict[str, object]:
    return _status(requires_replacement=False, in_texts=effect)


def _vocabulary(**keys: object) -> dict[str, object]:
    return {"vocabulary": {**VOCABULARY, **keys}}


def _typography(**keys: object) -> dict[str, object]:
    return {"typography": {**TYPOGRAPHY, **keys}}


def _output(**keys: object) -> dict[str, object]:
    return {"build": {"outputs": [{**OUTPUT, **keys}]}}


def _texts(**keys: object) -> dict[str, object]:
    return {"texts": {**TEXTS, **keys}}


ACCEPTED: dict[str, Change] = {
    "every section": {},
    **{f"null {section}": {section: None} for section in SECTIONS},
    **{f"empty {section}": {section: {}} for section in ("records", "build", "checks", "imports")},
    "every key of records": {
        "records": {**{kind.plural: ["a/*.yml"] for kind in RecordKind}, "exclude": ["archive"]}
    },
    "null lists of records": {
        "records": {**{kind.plural: None for kind in RecordKind}, "exclude": None}
    },
    "empty lists of records": {
        "records": {**{kind.plural: [] for kind in RecordKind}, "exclude": []}
    },
    "contexts": _vocabulary(contexts={"tone": ["plain", ""], "place": []}),
    "null contexts": _vocabulary(contexts=None),
    "empty relations": _vocabulary(relations=[]),
    "empty status name beside another": _vocabulary(statuses={"": ROLE, "in-use": ROLE}),
    **{
        f"severity {value!r} in texts": _in_texts({"term": value, "rule": value})
        for value in ("error", "warning", "off", False)
    },
    "empty in_texts": _in_texts({}),
    "null in_texts": _in_texts(None),
    "letters beyond ASCII in a digit name": _typography(digit_names=["Zéro", *DIGITS[1:]]),
    "no parameter": _typography(maximum_parameters=0),
    "negative parameters": _typography(maximum_parameters=-1),
    "more parameters than TeX": _typography(maximum_parameters=12),
    **{f"product {product.value}": _output(product=product.value) for product in Product},
    "output with overlays": _output(overlays=["variant"]),
    "output with null overlays": _output(overlays=None),
    "output without notation": _output(notations=[]),
    "output path outside the root": _output(path="../table.yml"),
    "null lists of build": {"build": {"denotes_targets": None, "outputs": None}},
    "empty lists of build": {"build": {"denotes_targets": [], "outputs": []}},
    **{
        f"check severity {value!r}": {"checks": {"form-collision": value}}
        for value in ("error", "warning", "off", False)
    },
    "every check of the catalog": {"checks": dict.fromkeys(default_severities(), "warning")},
    "every key of texts": _texts(
        exclude=["archive/", "a..b/*.md"],
        scope_table="scope.yml",
        masked=["inline-code"],
        math=["inline-math"],
        determiners=["the"],
        syntax="syntax.yml",
    ),
    "null lists of texts": _texts(exclude=None, masked=None, math=None, determiners=None),
    "empty lists of texts": _texts(paths=[], exclude=[], masked=[], math=[], determiners=[]),
    "every limit": {"imports": {"depth": 1, "records": 1, "bytes": 1}},
}
"""Changes of the base accepted by the schema and by the parser."""


def _lists_rejected(section: str, key: str, message_key: str) -> Iterator[Case]:
    """Values that a list of non-empty strings rejects, at one key of a section of the base."""
    base = BASE[section]
    assert isinstance(base, Mapping)
    for value in ("text", 1, {"a": "b"}, [1], [""], [None]):
        yield f"{section}.{key} = {value!r}", {section: {**base, key: value}}, message_key


def _strings_rejected(section: str, key: str) -> Iterator[Case]:
    """Values that a non-empty string rejects, at one key of a section of the base."""
    base = BASE[section]
    assert isinstance(base, Mapping)
    for value in ("", 1, ["a"], None):
        yield f"{section}.{key} = {value!r}", {section: {**base, key: value}}, f"{section}.{key}"


REJECTED: list[Case] = [
    # The root and the sections.
    ("unknown section", {"lexicon": {}}, "lexicon: unknown key"),
    ("key of the root other than a string", {1: "a"}, "1: unknown key"),  # type: ignore[dict-item]
    ("retired format key", {"schema_version": 1}, "schema_version: retired"),
    ("other version", {"_schema": "onomasia:configuration@2"}, "_schema: "),
    ("null format", {"_schema": None}, "_schema: "),
    *(
        (f"{section} = {value!r}", {section: value}, f"{section}: expected a mapping")
        for section in SECTIONS
        for value in (["a"], "text", 1, False)
    ),
    *(
        (f"unknown key of {section}", {section: {**BASE[section], "absent": 1}}, "absent: unknown")  # type: ignore[dict-item]
        for section in SECTIONS
    ),
    # records
    *(
        case
        for key in (*(kind.plural for kind in RecordKind), "exclude")
        for case in _lists_rejected("records", key, f"records.{key}")
    ),
    # vocabulary
    ("empty vocabulary", {"vocabulary": {}}, "vocabulary.default_status"),
    ("no statuses", {"vocabulary": _without(VOCABULARY, "statuses")}, "default_status"),
    ("null statuses", _vocabulary(statuses=None), "vocabulary.default_status"),
    ("empty statuses", _vocabulary(statuses={}), "vocabulary.default_status"),
    ("list of statuses", _vocabulary(statuses=["in-use"]), "vocabulary.statuses"),
    (
        "status name other than a string",
        _vocabulary(statuses={"in-use": ROLE, True: ROLE}),
        "vocabulary.statuses",
    ),
    ("null status", _vocabulary(statuses={"in-use": None}), "vocabulary.statuses.in-use"),
    ("status as a text", _vocabulary(statuses={"in-use": "a"}), "vocabulary.statuses.in-use"),
    ("status without requirement", _status(), "statuses.in-use.requires_replacement"),
    *(
        (
            f"requirement {value!r}",
            _status(requires_replacement=value),
            "statuses.in-use.requires_replacement",
        )
        for value in ("yes", 1, 0, None)
    ),
    ("unknown key of a status", _status(**ROLE, gloss="a"), "statuses.in-use.gloss: unknown"),
    ("in_texts as a text", _in_texts("off"), "statuses.in-use.in_texts"),
    ("in_texts as false", _in_texts(False), "statuses.in-use.in_texts"),
    ("unknown key of in_texts", _in_texts({"form": "off"}), "in_texts.form: unknown"),
    *(
        (f"{key} = {value!r} in texts", _in_texts({key: value}), f"in_texts.{key}: expected error")
        for key in ("term", "rule")
        for value in ("loud", "OFF", True, 0, None, ["off"])
    ),
    (
        "no default status",
        {"vocabulary": _without(VOCABULARY, "default_status")},
        "vocabulary.default_status",
    ),
    *_strings_rejected("vocabulary", "default_status"),
    ("no relations", {"vocabulary": _without(VOCABULARY, "relations")}, "vocabulary.relations"),
    ("null relations", _vocabulary(relations=None), "vocabulary.relations"),
    *_lists_rejected("vocabulary", "relations", "vocabulary.relations"),
    ("list of contexts", _vocabulary(contexts=["tone"]), "vocabulary.contexts"),
    (
        "context name other than a string",
        _vocabulary(contexts={1: ["a"]}),
        "vocabulary.contexts",
    ),
    *(
        (f"context {value!r}", _vocabulary(contexts={"tone": value}), "vocabulary.contexts.tone")
        for value in (None, "plain", [1], {"a": "b"})
    ),
    # typography
    *(
        (f"no {key}", {"typography": _without(TYPOGRAPHY, key)}, f"typography.{key}")
        for key in TYPOGRAPHY
    ),
    *_strings_rejected("typography", "base_placeholder"),
    *_strings_rejected("typography", "macro_prefix"),
    *_lists_rejected("typography", "digit_names", "typography.digit_names"),
    ("null digit names", _typography(digit_names=None), "typography.digit_names"),
    ("nine digit names", _typography(digit_names=DIGITS[:9]), "typography.digit_names"),
    ("eleven digit names", _typography(digit_names=[*DIGITS, "Ten"]), "typography.digit_names"),
    *(
        (
            f"digit name {name!r}",
            _typography(digit_names=[name, *DIGITS[1:]]),
            "typography.digit_names",
        )
        for name in ("Zer0", "Ze ro", "Ze-ro", "Ze_ro", "Zero\n", "")
    ),
    *(
        (
            f"maximum parameters {value!r}",
            _typography(maximum_parameters=value),
            "typography.maximum_parameters",
        )
        for value in ("9", 9.5, True, None)
    ),
    # build
    *_lists_rejected("build", "denotes_targets", "build.denotes_targets"),
    ("outputs as a mapping", {"build": {"outputs": OUTPUT}}, "build.outputs"),
    ("outputs as a text", {"build": {"outputs": "a"}}, "build.outputs"),
    ("null output", {"build": {"outputs": [None]}}, "build.outputs.0"),
    ("output as a text", {"build": {"outputs": ["a"]}}, "build.outputs.0"),
    ("unknown key of an output", _output(glossary="a"), "build.outputs.0.glossary: unknown"),
    *(
        (f"output without {key}", {"build": {"outputs": [_without(OUTPUT, key)]}}, f"0.{key}")
        for key in OUTPUT
    ),
    *(
        (f"product {value!r}", _output(product=value), "build.outputs.0.product")
        for value in ("term-table", "absent", "", None, 1)
    ),
    *(
        (f"output path {value!r}", _output(path=value), "build.outputs.0.path")
        for value in ("", None, 1)
    ),
    *(
        (f"output {key} {value!r}", _output(**{key: value}), f"build.outputs.0.{key}")
        for key in ("notations", "overlays")
        for value in ("base", [1], [""])
    ),
    ("output with null notations", _output(notations=None), "build.outputs.0.notations"),
    # checks
    ("check absent from the catalog", {"checks": {"absent-check": "off"}}, "absent-check: unknown"),
    *(
        (
            f"check severity {value!r}",
            {"checks": {"form-collision": value}},
            "checks.form-collision: expected error",
        )
        for value in ("loud", "OFF", True, 0, None, {"severity": "off"})
    ),
    # texts
    ("empty texts", {"texts": {}}, "texts.anagraphe"),
    ("no anagraphe", {"texts": _without(TEXTS, "anagraphe")}, "texts.anagraphe"),
    ("no paths", {"texts": _without(TEXTS, "paths")}, "texts.paths"),
    ("null paths", _texts(paths=None), "texts.paths"),
    *(
        case
        for key in ("anagraphe", "scope_table", "syntax")
        for case in _strings_rejected("texts", key)
    ),
    *(
        case
        for key in ("paths", "exclude", "masked", "math", "determiners")
        for case in _lists_rejected("texts", key, f"texts.{key}")
    ),
    *(
        (f"{key} leaving the root by {glob}", _texts(**{key: [glob]}), f"texts.{key}: the glob")
        for key in ("paths", "exclude")
        for glob in ("/notes/*.md", "../*.md", "notes/../../*.md", "notes/..", "..")
    ),
    # imports
    *(
        (f"limit {key} = {value!r}", {"imports": {key: value}}, f"imports.{key}")
        for key in ("depth", "records", "bytes")
        for value in (0, -1, "8", 1.5, True, None)
    ),
]
"""Changes of the base rejected by the schema and by the parser, with the key that the parser
names."""

PARSER_ONLY: list[Case] = [
    ("default status absent from the statuses", _vocabulary(default_status="a"), "is absent from"),
    ("anagraphe naming no file", _texts(anagraphe="absent.yml"), "anagraphe: names no file"),
    ("scope table naming no file", _texts(scope_table="absent.yml"), "scope_table: names no file"),
    ("syntax naming no file", _texts(syntax="absent.yml"), "syntax: names no file"),
    ("syntax that Merismos cannot read", _texts(syntax="anagraphe.yml"), "texts.masked: "),
    ("masked kind unknown to Merismos", _texts(masked=["code"]), "unknown kinds"),
    ("kind of mathematics unknown to Merismos", _texts(math=["formula"]), "unknown kinds"),
    (
        "digit name holding a character beyond ASCII that is no letter",
        _typography(digit_names=["Ze½ro", *DIGITS[1:]]),
        "expected ten words of letters",
    ),
    # JSON Schema holds 9.0 for an integer, and the parser requires the integer type of YAML.
    ("parameters written 9.0", _typography(maximum_parameters=9.0), "expected an integer"),
    *(
        (f"limit {key} written 8.0", {"imports": {key: 8.0}}, f"imports.{key}: expected an integer")
        for key in ("depth", "records", "bytes")
    ),
]
"""Changes of the base accepted by the schema and rejected by the parser."""


@pytest.fixture(name="root")
def _root(tmp_path: Path) -> Path:
    """Root of a consumer holding every file that the configurations name."""
    for name in FILES:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}\n", encoding="utf-8")
    syntax = resources.files(merismos) / "syntaxes" / "markdown-obsidian.yml"
    (tmp_path / "syntax.yml").write_text(syntax.read_text(encoding="utf-8"), encoding="utf-8")
    return tmp_path


@pytest.fixture(name="validator", scope="module")
def _validator() -> SchemaValidator:
    return SchemaValidator()


def _violations(validator: SchemaValidator, text: str) -> list[tuple[str, str]]:
    """Violations of the schema by the text of a configuration."""
    return list(validator.contract_errors(SCHEMA, yaml.safe_load(text)))


def _load(root: Path, text: str) -> Configuration:
    """Configuration that the parser reads from its text."""
    path = root / "onomasia.yml"
    path.write_text(text, encoding="utf-8")
    return load_configuration(root, path)


def _text(change: Change) -> str:
    """Text of the base under a change."""
    return yaml.safe_dump({**BASE, **change}, sort_keys=False, allow_unicode=True)


@pytest.mark.parametrize("change", ACCEPTED.values(), ids=ACCEPTED.keys())
def test_both_accept(root: Path, validator: SchemaValidator, change: Change) -> None:
    """The schema and the parser accept the configuration."""
    text = _text(change)
    assert not _violations(validator, text)
    _load(root, text)


@pytest.mark.parametrize(
    ("change", "message"), [case[1:] for case in REJECTED], ids=[case[0] for case in REJECTED]
)
def test_both_reject(root: Path, validator: SchemaValidator, change: Change, message: str) -> None:
    """The schema and the parser reject the configuration, the parser at the changed key."""
    text = _text(change)
    with pytest.raises(ConfigurationError) as raised:
        _load(root, text)
    assert message in str(raised.value)
    assert _violations(validator, text)


@pytest.mark.parametrize(
    ("change", "message"), [case[1:] for case in PARSER_ONLY], ids=[case[0] for case in PARSER_ONLY]
)
def test_only_the_parser_rejects(
    root: Path, validator: SchemaValidator, change: Change, message: str
) -> None:
    """The configuration breaks a constraint that the schema does not state."""
    text = _text(change)
    assert not _violations(validator, text)
    with pytest.raises(ConfigurationError) as raised:
        _load(root, text)
    assert message in str(raised.value)


@pytest.mark.parametrize(
    "document",
    [
        _without(BASE, "_schema"),
        {},
        None,
        [],
        "onomasia:configuration@1",
        datetime.date(2026, 1, 1),
    ],
    ids=["no format", "empty mapping", "empty file", "list", "text", "date"],
)
def test_both_reject_a_document_without_its_format(
    root: Path, validator: SchemaValidator, document: object
) -> None:
    """Both readers require a mapping that names its format."""
    text = yaml.safe_dump(document)
    assert _violations(validator, text)
    with pytest.raises(ConfigurationError):
        _load(root, text)


@pytest.mark.parametrize(
    ("bare", "severity"),
    [("off", Severity.OFF), ("no", Severity.OFF), ("warning", Severity.WARNING)],
)
def test_both_accept_a_bare_severity(
    root: Path, validator: SchemaValidator, bare: str, severity: Severity
) -> None:
    """YAML 1.1 reads a bare `off` as false, as it reads `no`."""
    text = f"_schema: onomasia:configuration@1\nchecks: {{form-collision: {bare}}}\n"
    assert not _violations(validator, text)
    assert _load(root, text).severities["form-collision"] is severity


def test_both_accept_the_minimal_configuration(root: Path, validator: SchemaValidator) -> None:
    """A file naming only its format holds the default configuration."""
    text = "_schema: onomasia:configuration@1\n"
    assert not _violations(validator, text)
    assert _load(root, text) == default_configuration(root)


def test_both_accept_the_packaged_defaults(root: Path, validator: SchemaValidator) -> None:
    """The packaged defaults, written as the configuration of a consumer, resolve to themselves:
    the catalog gives its severities, and `texts` gains its two required keys."""
    defaults = packaged_defaults()
    texts = defaults["texts"]
    assert isinstance(texts, Mapping)
    severities = {check: severity.value for check, severity in default_severities().items()}
    configuration = {**defaults, "checks": severities, "texts": {**texts, **TEXTS}}
    text = yaml.safe_dump({"_schema": BASE["_schema"], **configuration})
    assert not _violations(validator, text)
    loaded, default = _load(root, text), default_configuration(root)
    assert (loaded.vocabulary, loaded.typography) == (default.vocabulary, default.typography)
    assert (loaded.severities, loaded.imports) == (default.severities, default.imports)


def test_the_schema_lists_the_checks_of_the_catalog(validator: SchemaValidator) -> None:
    """The parser rejects a check absent from the catalog, so the schema names each check, and
    constrains the severity of each."""
    folder = resources.files("onomasia") / "data" / "schemas"
    schema = yaml.safe_load((folder / SCHEMA).read_text(encoding="utf-8"))
    catalog = list(default_severities())
    assert list(schema["properties"]["checks"]["properties"]) == catalog
    violations = _violations(validator, _text({"checks": dict.fromkeys(catalog, "loud")}))
    assert {pointer for pointer, _ in violations} == {f"/checks/{check}" for check in catalog}
