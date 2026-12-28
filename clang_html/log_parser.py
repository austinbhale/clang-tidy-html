"""Reads the text clang-tidy prints. Every warning ends with the name of its check: "message [check-name]"."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
PREFIX = re.compile(r"^(?:\[?\d{4}-\d\d-\d\dT\S+ | *\d+>)")  # CI timestamp, Visual Studio project number
HEADER = re.compile(
    r"(?:(?P<path>(?!// |\| ).+?)(?P<position>:\d+(?::\d+)?|\(\d+(?:,\d+)*\)) ?: )?"  # "// " and "| " start code
    r"(?:fatal )?(?P<severity>warning|error|remark|note)(?: \w+)? ?: (?P<message>.*)"
)
CHECKS = re.compile(r"(?:^|\s)\[([A-Za-z][\w.+#,-]*)\]$")
PROJECT = re.compile(r"\s\[[^\[\]]+\.\w*proj\]$")  # MSBuild adds "[C:\app\app.vcxproj]" to every warning
CODE = re.compile(r"\d+ \|")  # clang-tidy 15 and newer print code as "   5 | int x;"
CARET = re.compile(r"[~ ]*\^[~ ]*$")  # older versions print it as it is, and only this line below gives it away
PROGRESS = re.compile(
    r"\[ *\d+(?:/\d+|%)\]"
    r"|\d+ (?:warning|error)s? (?:and \d+ errors? )?(?:generated|treated as error)"
    r"|Suppressed \d+ warnings|Use -header-filter=|Found compiler error|Error while processing |Running clang-tidy "
    r"|(?:[A-Za-z]:\\.*|\S*)clang-tidy\S{0,50} +['\"]?-"  # without the limit, one crafted line can take minutes
)


@dataclass
class Diagnostic:
    severity: str  # "warning", "error", "remark" or "note"
    path: str  # "" when clang-tidy printed no location
    position: str  # ":5:12" or "(5,12)"
    message: str
    checks: list[str]
    body: list[str] = field(default_factory=list)  # the code and notes below it, as printed
    repeats: int = 1


def parse(log: str) -> list[Diagnostic]:
    """Return clang-tidy's diagnostics in printed order, with identical ones merged."""
    found = []
    current = None  # the diagnostic that the next lines belong to
    in_code = False
    lines = [PREFIX.sub("", line) for line in log.split("\n")]
    texts = [ANSI.sub("", line).strip() for line in lines]
    code = [CODE.match(text) or CARET.match(below) for text, below in zip(texts, [*texts[1:], ""])]
    for line, text, is_code, code_below in zip(lines, texts, code, [*code[1:], None]):
        header = None if is_code else HEADER.match(text)
        if header and header["severity"] == "note" and not header["path"] and current and not current.checks:
            header = None  # the warning has no name yet, so this is the next line of its message
        message, checks = split_checks(header["message"] if header else text)
        if header and header["severity"] == "note" and not has_own_check(checks, current):
            in_code = False
        elif header and (checks or header["path"]):
            current = Diagnostic(header["severity"], header["path"] or "", header["position"] or "", message, checks)
            in_code = False
            if checks:
                found.append(current)
            continue
        elif not text or PROGRESS.match(text):
            continue

        if current is None:
            continue
        if not current.checks:
            # Either the message has a line break in it and the name comes later, or this is another tool's warning.
            if is_code:
                current = None
                continue
            current.body.append(message)
            # Other output can end in "[i]" or "[OK]", so a name without a hyphen only counts right above the code.
            if checks and ("-" in checks[0] or code_below):
                current.message = "\n".join([current.message, *current.body]).rstrip()
                current.checks, current.body = checks, []
                found.append(current)
            continue
        if CODE.match(text):
            in_code = True
        elif in_code and not text.startswith("|"):
            current = None  # only more code or a header can follow code, so this is other output
            continue
        current.body.append(line.rstrip())
    return merge_identical(found)


def split_checks(message: str) -> tuple[str, list[str]]:
    message = PROJECT.sub("", message)
    match = CHECKS.search(message)
    if not match:
        return message, []
    return message[: match.start()], [name for name in match[1].split(",") if name != "-warnings-as-errors"]


def has_own_check(checks: list[str], current: Diagnostic | None) -> bool:
    """Notes can end in "[i]", so only a hyphenated name counts there."""
    return bool(checks) and "-" in checks[0] and not (current and set(checks) & set(current.checks))


def merge_identical(diagnostics: list[Diagnostic]) -> list[Diagnostic]:
    """A warning in a header is printed once for every source file that includes it."""
    merged = {}
    for one in diagnostics:
        key = (one.severity, one.path, one.position, one.message, tuple(one.checks), tuple(one.body))
        if key in merged:
            merged[key].repeats += 1
        else:
            merged[key] = one
    return list(merged.values())
