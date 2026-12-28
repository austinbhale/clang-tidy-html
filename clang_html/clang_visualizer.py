"""The clang-tidy-html command, and the same thing as a function."""

from __future__ import annotations

import argparse
import codecs
import re
import sys
from pathlib import Path

from .log_parser import parse
from .report import render, summary


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="clang-tidy-html", description="Turn a clang-tidy log into a single HTML report."
    )
    parser.add_argument("file", help="the output of clang-tidy, or - to read standard input")
    parser.add_argument(
        "-o",
        "--out",
        nargs="?",
        const="clang.html",
        default="clang.html",
        help="the report to write, or - for standard output (default: %(default)s)",
    )
    parser.add_argument(
        "-d",
        "--checks_dict_url",
        nargs="?",
        metavar="URL",
        help="the documentation to link to, if not the latest, such as "
        "https://releases.llvm.org/18.1.8/tools/clang/tools/extra/docs/clang-tidy/checks/list.html",
    )
    args = parser.parse_args()
    try:
        found = clang_tidy_visualizer(args.file, args.out, args.checks_dict_url)
    except OSError as error:
        print(f"clang-tidy-html: {error}", file=sys.stderr)
        return 1
    print(found if args.out == "-" else f"Wrote {args.out}: {found}", file=sys.stderr)
    return 0


def clang_tidy_visualizer(
    tidy_log_file: str | Path, output_html_file: str | Path = "clang.html", checks_dict_url: str | None = None
) -> str:
    """Write an HTML report for a clang-tidy log and return a summary, such as "12 warnings from 8 checks".

    A file named "-" is standard input or output. checks_dict_url is the list of checks of the LLVM version whose
    documentation the report should link to. The latest one is the default.
    """
    log = decode(sys.stdin.buffer.read() if str(tidy_log_file) == "-" else Path(tidy_log_file).read_bytes())
    diagnostics = parse(log)
    report = render(diagnostics, log, checks_dict_url).encode()
    if str(output_html_file) == "-":
        sys.stdout.buffer.write(report)
    else:
        Path(output_html_file).write_bytes(report)
    return summary(diagnostics)


def decode(log: bytes) -> str:
    # PowerShell 5 writes UTF-16 when output is redirected with ">".
    utf_16 = log.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
    return re.sub("\r\n?", "\n", log.decode("utf-16" if utf_16 else "utf-8-sig", "replace"))
