"""Reads the text clang-tidy prints. Every warning ends with the name of its check: "message [check-name]"."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
TIMESTAMP = re.compile(r"^\[?\d{4}-\d\d-\d\dT\S+ ")  # CI logs can have one in front of every line
# Visual Studio's number of a project: "2>" or, in front of more lines without it, "     2>ClangTidy:"
NUMBER = re.compile(r"(?P<project>\d+|[ \d]{5}\d)>(?P<target>[^\s:]+:\s*$)?")
HEADER = re.compile(
    r"(?:(?P<path>(?!// |\| ).+?)(?P<position>:\d+(?::\d+)?|\(\d+(?:,\d+)*\)) ?: "  # "// " and "| " start code
    r"|[A-Z]+ : )?"  # MSBuild prints "EXEC : " or "CUSTOMBUILD : " when there is no location
    r"(?:fatal )?(?P<severity>warning|error|remark|note)(?: \w+)? ?: (?P<message>.*)"
)
CHECKS = re.compile(r"(?:^|\s)\[([A-Za-z][\w.+#,-]*)\]$")
PROJECT = re.compile(r"\s\[[^\[\]]+\.\w*proj\]$")  # MSBuild adds "[C:\app\app.vcxproj]" to every warning
CODE = re.compile(r"\d+ \|")  # clang-tidy 17 and newer print code as "   5 | int x;"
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
    lines = [line for line in read_lines(log) if not is_progress(line)]
    texts = [PROJECT.sub("", ANSI.sub("", line).strip()) for line in lines]
    code = [CODE.match(text) or CARET.match(below) for text, below in zip(texts, [*texts[1:], ""])] + [None]
    # An unknown prefix on every line hides the code, but not the "^" at the end of a line. Then all text is kept.
    hidden_code = not any(code) and any(text.rstrip("~ ").endswith("^") for text in texts)
    for n, (line, text) in enumerate(zip(lines, texts)):
        rest, checks = split_checks(text)
        header = None if code[n] else HEADER.match(text)
        unnamed = current and not current.checks  # its message goes on in the next line, or another tool printed it
        if unnamed and current.path and header and not header["path"] and (not checks or code[n + 1]):
            header = None  # the next line of that message, because a new error without a location has no code below
        note = header and header["severity"] == "note" and not has_own_check(checks, current)
        if header and not note:
            message, _ = split_checks(header["message"])
            current = Diagnostic(header["severity"], header["path"] or "", header["position"] or "", message, checks)
            if checks:
                found.append(current)
            continue
        if current is None or not text:
            continue

        if unnamed:
            if code[n] or note:
                current = None  # the message is over, and clang-tidy would have named the check
            # Other output can end in "[i]" or "[some-page]". A name without a hyphen only counts right above the code,
            # and without a location, only the names of clang and clang-tidy themselves count.
            elif checks and (("-" in checks[0] or code[n + 1]) if current.path else checks[0].startswith("clang-")):
                current.message = "\n".join([current.message, *current.body, rest]).rstrip()
                current.checks, current.body = checks, []
                found.append(current)
            else:
                current.body.append(text)
            continue
        fix = CARET.match(texts[n - 1]) and is_fix(*lines[n - 2 : n + 1])
        if code[n] or CARET.match(text) or fix or text.startswith("|") or note or hidden_code:
            current.body.append(line.rstrip())
        elif current.body:
            current = None  # nothing else belongs to a warning, but there can be other output above its code
    return merge_identical(found)


def read_lines(log: str) -> list[str]:
    """Visual Studio builds several projects at the same time and mixes their lines, so put them back in order."""
    lines = [TIMESTAMP.sub("", line) for line in log.split("\n")]
    projects, project, numbered = defaultdict(list), None, False
    for line in lines:
        number = NUMBER.match(line)
        if number:
            project, line = number["project"], line[number.end() :]
            numbered = numbered or number["target"] or HEADER.match(ANSI.sub("", line).strip())
        if not (number and number["target"]):
            projects[project].append(line)
    if not numbered:
        return lines  # in other logs, "1>" is code
    return [line for lines in projects.values() for line in lines]


def is_progress(line: str) -> bool:
    """Status lines can be anywhere, even between a warning and its code."""
    text = ANSI.sub("", line).strip()
    return bool(PROGRESS.match(text) and not HEADER.match(text))


def split_checks(message: str) -> tuple[str, list[str]]:
    match = message.endswith("]") and CHECKS.search(message)
    if not match:
        return message, []
    return message[: match.start()], [name for name in match[1].split(",") if name != "-warnings-as-errors"]


def has_own_check(checks: list[str], current: Diagnostic | None) -> bool:
    """Notes can end in "[i]", so only a hyphenated name counts there."""
    return bool(checks) and "-" in checks[0] and not (current and set(checks) & set(current.checks))


def is_fix(code: str, caret: str, text: str) -> bool:
    """Up to version 16, a suggested fix is a bare line below the caret. Build output there rarely lines up with code."""
    code, caret, text = (ANSI.sub("", line) for line in (code, caret, text))
    start = len(text) - len(text.lstrip())
    replaces = caret[start : start + 1].strip()
    inserts = code[:start].strip() and not re.match(r"\w\w", code[start - 1 :])
    return bool(replaces or inserts) or text.split()[0] in ("static", "inline", "const")


def merge_identical(diagnostics: list[Diagnostic]) -> list[Diagnostic]:
    """A warning in a header is printed once for every source file that includes it."""
    merged = {}
    for one in diagnostics:
        key = (one.severity, one.path, one.position, one.message, tuple(one.checks)), tuple(one.body)
        if key in merged:
            merged[key].repeats += 1
        else:
            merged[key] = one
    with_code = {warning for warning, body in merged if body}
    # MSBuild ends with a list of all warnings, without their code.
    return [one for (warning, body), one in merged.items() if body or warning not in with_code]
