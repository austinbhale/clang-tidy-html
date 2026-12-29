import subprocess
import sys
from pathlib import Path

import pytest

SAMPLE = (Path(__file__).parent.parent / "examples" / "sample.log").read_bytes()
SUMMARY = "1 error and 5 warnings from 6 checks, plus 2 repeats"
WARNING = "a.cpp:1:1: warning: don’t use naïve casts [misc-x]\r\n"


@pytest.fixture
def run(tmp_path):
    (tmp_path / "tidy.log").write_bytes(SAMPLE)

    def run(*args, stdin=b""):
        return subprocess.run(
            [sys.executable, "-m", "clang_html", *args], cwd=tmp_path, input=stdin, capture_output=True, check=False
        )

    return run


def files(folder):
    return sorted(path.name for path in folder.iterdir())


def test_writes_the_report_and_nothing_else(run, tmp_path):
    result = run("tidy.log")
    assert (result.returncode, result.stdout) == (0, b"")
    assert result.stderr.decode().strip() == f"Wrote clang.html: {SUMMARY}"
    assert files(tmp_path) == ["clang.html", "tidy.log"]
    assert (tmp_path / "clang.html").read_text("utf-8").count("<article ") == 6


def test_reads_standard_input_and_writes_standard_output(run, tmp_path):
    result = run("-", "-o", "-", stdin=SAMPLE)
    assert result.returncode == 0
    assert result.stderr.decode().strip() == SUMMARY
    assert result.stdout.startswith(b"<!doctype html>")
    assert result.stdout.count(b"<article ") == 6
    assert files(tmp_path) == ["tidy.log"]


def test_python_function_writes_the_same_report(run, tmp_path):
    from clang_html import clang_tidy_visualizer

    run("tidy.log", "-o", "command.html", "-d", "https://example.com/14.0.0/checks/list.html")
    summary = clang_tidy_visualizer(
        tmp_path / "tidy.log", tmp_path / "function.html", "https://example.com/14.0.0/checks/list.html"
    )
    assert summary == SUMMARY
    report = (tmp_path / "function.html").read_text("utf-8")
    assert report == (tmp_path / "command.html").read_text("utf-8")
    assert "https://example.com/14.0.0/checks/modernize-use-nullptr.html" in report


@pytest.mark.parametrize(
    "args, problem",
    [(["missing.log"], "missing.log"), (["tidy.log", "-o", "missing/clang.html"], "clang.html")],
    ids=["no log", "no output folder"],
)
def test_file_problems_give_one_line_and_exit_code_1(run, tmp_path, args, problem):
    result = run(*args)
    (line,) = result.stderr.decode().splitlines()
    assert result.returncode == 1
    assert problem in line
    assert files(tmp_path) == ["tidy.log"]


@pytest.mark.parametrize("args, code", [([], 2), (["tidy.log", "--no-such-option"], 2), (["--help"], 0)])
def test_exit_code_for_arguments(run, args, code):
    assert run(*args).returncode == code


@pytest.mark.parametrize(
    "log",
    [
        WARNING.encode("utf-8"),
        WARNING.encode("utf-8-sig"),
        WARNING.encode("utf-16"),
        b"\xff\xfe".join([WARNING.encode()] * 2),
    ],
    ids=["UTF-8", "UTF-8 with a mark", "PowerShell 5 redirect", "stray bytes"],
)
def test_reads_any_encoding(run, log):
    report = run("-", "-o", "-", stdin=log).stdout.decode("utf-8")
    assert "</span> don’t use naïve casts</h3>\n<p><b>a.cpp:1:1</b></p>" in report
    assert "\r" not in report
