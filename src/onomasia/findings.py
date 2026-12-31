"""
Findings log: the issues of a run written in the findings profile of the gate Elenchos.

Each issue becomes one result. The rule is the check of the catalog, and the level is the severity
of the issue, after the configuration of the consumer. The resource is the path of the record or
of the text, relative to the root of the consumer. The locus is the JSON Pointer of the offending
value in a record, or the typed locus of a defect in a text, `term:<glossary>` or
`symbol:<notation>`. The discriminator is the offending content, such as the form matched in a
text. A record read from another repository keeps its resource `<repository>:<path>`, since the
profile names no form for a file read at a commit of another repository.

Functions
---------
sarif_log(issues, stopped) -> dict
    Write the findings log of a run.
"""

from typing import Any, Literal, Sequence

import elenchos_profile as profile

from . import __version__
from .issues import Issue, Severity, packaged_defaults

TOOL = "onomasia"
"""Driver name of the log, the first component of each identity."""

_LEVELS: dict[Severity, Literal["error", "warning"]] = {
    Severity.ERROR: "error",
    Severity.WARNING: "warning",
}
"""Level of the result of an issue; the sink records no issue of severity `off`."""


def _tool() -> profile.Tool:
    """Return the driver, with one rule per check of the catalog and its default severity."""
    checks = packaged_defaults()["checks"]
    assert isinstance(checks, dict)
    return profile.Tool(
        name=TOOL,
        version=__version__,
        rules=[
            profile.Rule(check, entry["gloss"], entry["severity"])
            for check, entry in checks.items()
        ],
    )


def _finding(issue: Issue) -> profile.Finding:
    """Return the finding of the profile at the record or the text of an issue."""
    return profile.Finding(
        rule_id=issue.check,
        message=issue.message,
        resource=f"path:{issue.resource}",
        locus=issue.pointer or issue.locus,
        region=None if issue.line is None else profile.Region(issue.line),
        level=_LEVELS[issue.severity],
        discriminator=issue.discriminator,
    )


def sarif_log(issues: Sequence[Issue], stopped: str | None = None) -> dict[str, Any]:
    """
    Write the findings log of a run of `onomasia check` or `onomasia build`.

    Parameters
    ----------
    issues : Sequence[Issue]
        Issues of the run, each with a resource relative to the root of the consumer.
    stopped : str, optional
        Why the run could not start; the log then holds a failed run without results.

    Returns
    -------
    dict
        The log in the canonical form of the profile, which `elenchos_profile.log_text` writes as
        text.
    """
    if stopped is not None:
        return profile.build_log(_tool(), [], profile.Incomplete([stopped], begun=False))
    return profile.build_log(_tool(), [_finding(issue) for issue in issues])
