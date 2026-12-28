"""Builds the report: one HTML page that needs no other files and no network."""

from __future__ import annotations

import re
from collections import Counter
from html import escape
from importlib.resources import files
from string import Template
from urllib.parse import quote

from .log_parser import Diagnostic

CHECKS_URL = "https://clang.llvm.org/extra/clang-tidy/checks/list.html"
RELEASE_CHECKS_URL = "https://releases.llvm.org/{}/tools/clang/tools/extra/docs/clang-tidy/checks/list.html"
COMPILER_FLAGS_URL = "https://clang.llvm.org/docs/DiagnosticsReference.html"
# Other names are custom checks, which LLVM has no page for.
LLVM_CHECK = re.compile(
    r"(abseil|altera|android|boost|bugprone|cert|clang-analyzer|concurrency|cppcoreguidelines|darwin|fuchsia|google"
    r"|hicpp|linuxkernel|llvm|llvmlibc|misc|modernize|mpi|objc|openmp|performance|portability|readability|zircon)-(.+)"
)
LAST_DOCUMENTED = {"hicpp": "22.1.0", "zircon": "23.1.0"}  # modules that LLVM has removed
ANSI_PARTS = re.compile(r"\x1b\[([0-?]*)[ -/]*([@-~])")


def docs_link(check: str, docs_url: str | None = None) -> str | None:
    """Return the page that documents a check. docs_url is the list of checks for another LLVM version."""
    if check.startswith("clang-diagnostic-") and check != "clang-diagnostic-error":
        flag = check.replace("clang-diagnostic-", "W", 1).lower()
        return COMPILER_FLAGS_URL + "#" + re.sub("[^a-z0-9]+", "-", flag).strip("-")
    match = LLVM_CHECK.fullmatch(check)
    if not match:
        return None
    module, name = match.groups()
    if not docs_url:
        docs_url = RELEASE_CHECKS_URL.format(LAST_DOCUMENTED[module]) if module in LAST_DOCUMENTED else CHECKS_URL
    release = re.search(r"/(\d+)\.\d+\.\d+/", docs_url)
    page = check if release and int(release[1]) < 15 else f"{module}/{name}"  # LLVM 15 moved the pages into folders
    return f"{docs_url.rpartition('/')[0]}/{page}.html"


def ansi_to_html(text: str) -> str:
    """Escape text and turn its terminal colour codes into styled spans."""
    html, bold, color = [], "", ""
    parts = ANSI_PARTS.split(text)
    for plain, codes, command in zip(parts[::3], [*parts[1::3], ""], [*parts[2::3], ""]):
        style = f"{bold} {color}".strip()
        plain = escape(plain)
        html.append(f'<span class="{style}">{plain}</span>' if style and plain else plain)
        if command != "m":
            continue
        for code in codes.split(";"):
            code = code.lstrip("0")
            if code == "":
                bold, color = "", ""
            elif code == "1":
                bold = "bold"
            elif code == "22":
                bold = ""
            elif code in ("38", "48"):
                break  # the rest describes a custom colour
            elif code[:-1] in ("3", "9"):
                color = f"c{code[-1]}" if code[-1] in "123456" else ""
    return "".join(html)


def summary(diagnostics: list[Diagnostic]) -> str:
    counted = without_notes(diagnostics)
    severities = Counter(one.severity for one in counted)
    text = " and ".join(plural(severities[name], name) for name in ("error", "warning") if severities[name])
    if not text:
        return "0 warnings"
    text += f" from {plural(len({check for one in counted for check in one.checks}), 'check')}"
    in_log = sum(one.repeats for one in counted)
    return text if in_log == len(counted) else f"{text} ({in_log:,} in the log, repeats merged)"


def render(diagnostics: list[Diagnostic], log: str, docs_url: str | None = None) -> str:
    counted = without_notes(diagnostics)
    counts = Counter(check for one in counted for check in one.checks)
    errors = Counter(check for one in counted if one.severity == "error" for check in one.checks)
    checks = {check for one in diagnostics for check in one.checks}
    first = {check: one for one in reversed(diagnostics) for check in one.checks}
    page = Template(files(__package__).joinpath("report.html").read_text("utf-8"))
    return page.substitute(
        summary=summary(diagnostics),
        total=f"{len(counted):,}",
        docs=escape(docs_url or CHECKS_URL),
        checks="\n".join(
            f'<li><a href="#{anchor(check)}" data-docs="{escape(docs_link(check, docs_url) or "")}">'
            f'{escape(check)} <span class="count">{counts[check]:,}</span></a></li>'
            for check in sorted(checks, key=lambda check: (-errors[check], -counts[check], check))
        ),
        diagnostics="\n".join(render_diagnostic(one, first) for one in diagnostics),
        log=ansi_to_html(log),
    )


def render_diagnostic(one: Diagnostic, first: dict[str, Diagnostic]) -> str:
    file_start = max(one.path.rfind("/"), one.path.rfind("\\")) + 1
    checks = " ".join(f'<a href="#{anchor(check)}">{escape(check)}</a>' for check in one.checks)
    # Where scripts are blocked, as in Jenkins, the link of a check goes to its first warning.
    first_of = "".join(f'<span id="check-{escape(check)}"></span>' for check in one.checks if first[check] is one)
    targets = f"<noscript>{first_of}</noscript>" if first_of else ""
    repeats = f" <span>seen {one.repeats:,} times</span>" if one.repeats > 1 else ""
    code = re.sub(r"(?m)^.*?:\d+:\d+: note: ", r"<b>\g<0></b>", ansi_to_html("\n".join(one.body)))
    return (
        f'<article class="{one.severity}" data-checks="{escape(" ".join(one.checks))}">{targets}\n'
        f'<header><h3><span class="severity">{one.severity}</span> {escape(one.message)}</h3>\n'
        f"<p>{escape(one.path[:file_start])}<b>{escape(one.path[file_start:] + one.position)}</b></p>\n"
        f"<p>{checks}{repeats}</p></header>\n" + (f'<pre tabindex="0">{code}</pre>\n' if code else "") + "</article>"
    )


def without_notes(diagnostics: list[Diagnostic]) -> list[Diagnostic]:
    return [one for one in diagnostics if one.severity in ("error", "warning")]


def anchor(check: str) -> str:
    return quote(f"check-{check}", safe="+")  # a check can be named "log", and "#log" is the original log


def plural(count: int, word: str) -> str:
    return f"{count:,} {word}" + ("" if count == 1 else "s")
