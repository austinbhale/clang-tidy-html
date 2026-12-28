import time
from collections import Counter
from pathlib import Path

import pytest

from clang_html.log_parser import Diagnostic, parse

ROOT = Path(__file__).parent.parent
WARNING = "/src/a.cpp:5:12: warning: use nullptr [modernize-use-nullptr]"
CODE = "    5 |   int *p = 0;"
GCC = "/src/a.cpp:4:7: warning: unused variable 'x' [-Wunused-variable]"


def saved(name):
    return parse((ROOT / name).read_text("utf-8"))


@pytest.mark.parametrize(
    "log, checks",
    [
        (
            "examples/sample.log",
            {
                "llvm-include-order": 1,
                "readability-inconsistent-declaration-parameter-name": 1,
                "android-cloexec-fopen": 2,
                "hicpp-braces-around-statements": 2,
                "clang-analyzer-security.insecureAPI.strcpy": 1,
                "readability-braces-around-statements": 2,
                "google-readability-braces-around-statements": 1,
            },
        ),
        (
            "tests/logs/clang-tidy-14.log",
            {
                "hicpp-braces-around-statements": 3,
                "clang-diagnostic-unused-variable": 1,
                "readability-magic-numbers": 2,
                "hicpp-use-nullptr,modernize-use-nullptr": 1,
                "clang-analyzer-core.NullDereference": 1,
            },
        ),
        *(
            (
                log,
                {
                    "readability-braces-around-statements": 3,
                    "clang-diagnostic-unused-variable": 1,
                    "cppcoreguidelines-avoid-magic-numbers,readability-magic-numbers": 3,
                    "cppcoreguidelines-avoid-magic-numbers": 1,
                    "modernize-use-nullptr": 1,
                    "clang-analyzer-core.NullDereference": 1,
                    "google-explicit-constructor": 1,
                    "readability-make-member-function-const": 1,
                },
            )
            for log in ("tests/logs/clang-tidy-23.log", "tests/logs/clang-tidy-23-color.log")
        ),
        (
            "tests/logs/run-clang-tidy.log",
            {"readability-magic-numbers": 3, "google-explicit-constructor": 1},
        ),
        (
            "tests/logs/visual-studio.log",
            {
                "readability-braces-around-statements": 3,
                "cppcoreguidelines-avoid-magic-numbers,readability-magic-numbers": 3,
                "cppcoreguidelines-avoid-magic-numbers": 1,
                "modernize-use-nullptr": 1,
                "google-explicit-constructor": 1,
            },
        ),
    ],
)
def test_real_logs(log, checks):
    assert Counter(",".join(found.checks) for found in saved(log)) == checks


def test_every_part_of_a_warning():
    code = "  if (w.size_ > 3) *p = w.size_;"
    source = r"C:\demo\src\b.cpp"
    assert saved("tests/logs/clang-tidy-14.log")[-1] == Diagnostic(
        severity="warning",
        path=source,
        position=":4:23",
        message="Dereference of null pointer (loaded from variable 'p')",
        checks=["clang-analyzer-core.NullDereference"],
        body=[
            code,
            "                    ~ ^",
            f"{source}:3:3: note: 'p' initialized to a null pointer value",
            "  int *p = nullptr;",
            "  ^~~~~~",
            f"{source}:4:7: note: Assuming field 'size_' is > 3",
            code,
            "      ^~~~~~~~~~~",
            f"{source}:4:3: note: Taking true branch",
            code,
            "  ^",
            f"{source}:4:23: note: Dereference of null pointer (loaded from variable 'p')",
            code,
            "                    ~ ^",
        ],
        repeats=1,
    )


@pytest.mark.parametrize(
    "line, path, position, checks",
    [
        pytest.param(*case, id=name)
        for name, case in {
            "indented": (f"  {WARNING}", "/src/a.cpp", ":5:12", ["modernize-use-nullptr"]),
            "trailing spaces": (f"{WARNING}   ", "/src/a.cpp", ":5:12", ["modernize-use-nullptr"]),
            "MSBuild": (
                r"C:\my app\a.cpp(5,12): warning : use nullptr [modernize-use-nullptr] [C:\my app\a.vcxproj]",
                r"C:\my app\a.cpp",
                "(5,12)",
                ["modernize-use-nullptr"],
            ),
            "MSBuild with a range": ("a.cpp(5,12,5,20): warning : x [misc-x]", "a.cpp", "(5,12,5,20)", ["misc-x"]),
            "warnings as errors": (
                "/src/a.cpp:5:12: error: use nullptr [modernize-use-nullptr,-warnings-as-errors]",
                "/src/a.cpp",
                ":5:12",
                ["modernize-use-nullptr"],
            ),
            "no location": ("error: no input files [clang-diagnostic-error]", "", "", ["clang-diagnostic-error"]),
            "+ in the name": (
                "a.cpp:1:1: warning: x [clang-diagnostic-c++17-extensions]",
                "a.cpp",
                ":1:1",
                ["clang-diagnostic-c++17-extensions"],
            ),
            "# in the name": (
                "a.cpp:1:1: warning: x [clang-diagnostic-#warnings]",
                "a.cpp",
                ":1:1",
                ["clang-diagnostic-#warnings"],
            ),
            "brackets in the message": (
                "a.cpp:1:1: warning: do not use 'int[3]' [cppcoreguidelines-avoid-c-arrays]",
                "a.cpp",
                ":1:1",
                ["cppcoreguidelines-avoid-c-arrays"],
            ),
            "custom check": ("a.cpp:1:1: warning: x [Company_Style]", "a.cpp", ":1:1", ["Company_Style"]),
        }.items()
    ],
)
def test_warning_line_formats(line, path, position, checks):
    (found,) = parse(line)
    assert (found.path, found.position, found.checks) == (path, position, checks)


@pytest.mark.parametrize(
    "text",
    [
        GCC,
        r"C:\s\a.cpp(4,7): warning C4101: 'x': unreferenced local variable [C:\s\a.vcxproj]",
        "/src/a.cpp:4:7: error: expected ';' before '}' token\n  total += values [i]",
        "/src/a.cpp:4:7: error: expected ';' before '}' token\n    4 |   use(p) // see [modernize-use-nullptr]",
        "/src/a.cpp:4:7: error: expected ';' before '}' token\n  use(p) // see [modernize-use-nullptr]\n        ^",
        "clang-tidy -checks=-*,modernize-use-nullptr a.cpp",
        "Enabled checks:\n    modernize-use-auto\n    modernize-use-nullptr\n",
        "make: *** [Makefile:5: all] Error 1",
        "",
    ],
)
def test_other_output_is_not_a_warning(text):
    assert parse(text) == []


@pytest.mark.parametrize(
    "code", [CODE, "  int *p = 0; // readability-magic-numbers"], ids=["clang-tidy 15+", "clang-tidy 14"]
)
@pytest.mark.parametrize(
    "after",
    [
        f"{GCC}\n    4 |   int x;",
        "/src/a.cpp:4:7: error: expected ';'\n  int x\n       ^",
        "/src/a.cpp:4: warning: from a tool that prints no column\n  int x",
        "C:\\s\\a.cpp(4,7): warning C4101: 'x': unreferenced local variable [C:\\s\\a.vcxproj]\n  int x",
        "/src/a.cpp:1:10: fatal error: 'x.h' file not found\n#include \"x.h\"\n         ^",
        "/src/a.cpp:9:3: remark: f inlined into main [-Rpass=inline]\n  f();\n  ^",
        "\n[2/2][0.7s] /usr/bin/clang-tidy -p=. /src/b.cpp",
        "/usr/bin/clang-tidy-14 -p=/build /src/b.cpp",
        r"C:\Program Files\LLVM\bin\clang-tidy.exe  -p=. b.cpp",
        "[ 50%] Building CXX object a.cpp.o",
        "1 warning generated.",
        "2 warnings and 1 error generated.",
        "1 warning treated as error",
        "Suppressed 65774 warnings (65774 in non-user code).",
        "Use -header-filter=.* to display errors from all non-system headers. Use -system-headers to display errors from system headers as well.",
        "Found compiler error(s).",
        "Error while processing /src/a.cpp.",
    ],
)
def test_other_output_is_kept_out_of_the_warning(code, after):
    (found,) = parse(f"{WARNING}\n{code}\n{after}\n")
    assert found.body == [code]


def test_build_output_after_the_code_is_kept_out():
    (found,) = parse(f"{WARNING}\n{CODE}\n      |            ^\nLib:\n  Lib.exe /NOLOGO\n")
    assert found.body == [CODE, "      |            ^"]


@pytest.mark.parametrize("code", ["// TODO ", "f(); // "])
@pytest.mark.parametrize(
    "number, margin, fix",
    [("   12 | ", "      | ", "// TODO: me - "), ("", "", "// TODO(me): ")],
    ids=["clang-tidy 15+", "clang-tidy 14"],
)
def test_code_that_quotes_a_warning_is_still_code(code, number, margin, fix):
    quote = "a.cpp:3:3: warning: use nullptr [modernize-use-nullptr]"
    body = [f"{number}{code}{quote}", f"{margin}^~~~~~~", f"{margin}{fix}{quote}"]
    (found,) = parse("\n".join([WARNING, *body]))
    assert found.body == body


def test_progress_in_the_middle_of_a_warning():
    (found,) = parse(f"{WARNING}\nSuppressed 2 warnings (1 NOLINT, 1 with check filters).\n{CODE}\n")
    assert found.body == [CODE]


def test_note_without_a_location_stays_with_its_warning():
    note = "note: this fix will not be applied because it overlaps with another fix"
    (found,) = parse(f"{WARNING}\n{CODE}\n{note}\n")
    assert found.body == [CODE, note]


@pytest.mark.parametrize(
    "rest, message",
    [
        ("see the guide [misc-x]", "use g()\nsee the guide"),
        ("note: not h() [misc-x]", "use g()\nnote: not h()"),
        (" [misc-x]", "use g()"),
    ],
)
def test_message_with_a_line_break(rest, message):
    (found,) = parse(f"a.cpp:5:12: warning: use g()\n{rest}\n{CODE}\n")
    assert (found.message, found.checks, found.body) == (message, ["misc-x"], [CODE])


@pytest.mark.parametrize("code", [CODE, "  int *p = 0;\n           ^"], ids=["clang-tidy 15+", "clang-tidy 14"])
def test_custom_check_after_a_line_break(code):
    (found,) = parse(f"a.cpp:5:12: warning: use g()\nsee the guide [Company_Style]\n{code}\n")
    assert (found.message, found.checks) == ("use g()\nsee the guide", ["Company_Style"])
    assert found.body == code.split("\n")


@pytest.mark.parametrize(
    "prefix",
    ["2026-12-28T11:39:2{}.123Z ", "[2026-12-28T11:39:2{}.123Z] ", "{}>", "     {}>"],
    ids=["GitHub Actions", "Jenkins", "Visual Studio", "MSBuild"],
)
def test_text_added_to_every_line_is_removed(prefix):
    (found,) = parse("\n".join(prefix.format(n) + line for n, line in enumerate([WARNING, CODE] * 2)))
    assert (found.path, found.body, found.repeats) == ("/src/a.cpp", [CODE], 2)


def test_note_with_its_own_check_is_listed_as_a_note():
    note = "/src/a.cpp:9:9: note: inferred assignment of ID-dependent value [altera-id-dependent-backward-branch]"
    warning, listed = parse(f"{WARNING}\n  int *p = 0;\n{note}\n  int q = p;\n")
    assert warning.body == ["  int *p = 0;"]
    assert (listed.severity, listed.checks, listed.body) == (
        "note",
        ["altera-id-dependent-backward-branch"],
        ["  int q = p;"],
    )


def test_note_with_its_own_check_can_follow_another_tools_warning():
    (listed,) = parse(f"b.cpp:1:1: warning: unused\n{WARNING.replace('warning', 'note')}\n")
    assert (listed.severity, listed.path) == ("note", "/src/a.cpp")


def test_note_repeating_its_warnings_check_stays_with_the_warning():
    note = "/src/a.cpp:9:9: note: declared here [modernize-use-nullptr]"
    (found,) = parse(f"{WARNING}\n{note}\n")
    assert found.body == [note]


def test_identical_warnings_merge():
    widget = [found for found in saved("tests/logs/run-clang-tidy.log") if found.path.endswith("widget.h")]
    assert [found.repeats for found in widget] == [2, 2]


def test_same_warning_with_different_notes_does_not_merge():
    note = "/src/{}.cpp:1:1: note: in instantiation requested here"
    first, second = parse(f"{WARNING}\n{note.format('b')}\n{WARNING}\n{note.format('c')}\n")
    assert first.repeats == second.repeats == 1


@pytest.mark.parametrize(
    "piece",
    [
        " ",
        "[",
        " [a-b",
        "a:1",
        "a(1",
        "a(1,1",
        "1",
        "1>",
        "\x1b[",
        " \n",
        "x\n",
        "a.cpp:1:1: error: x\n",
        "C:\\clang-tidy",
    ],
)
def test_time_grows_in_step_with_size(piece):
    started = time.perf_counter()
    parse("a.cpp:1:1: warning: " + piece * 50_000 + "x")
    parse(piece * 50_000 + "x")
    assert time.perf_counter() - started < 5
