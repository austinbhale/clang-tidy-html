"""From real clang-tidy output to the finished report, checked against clang-tidy's own export of what it found."""

import re
import subprocess
import sys

from clang_tidy import get_executable

SOURCE = r"""
[[deprecated("use g()\nsee the guide")]] void f();
struct Widget {
  Widget(int size) : size_(size) {}
  int size_;
};
int area(const Widget *w) {
  int unused = 7;
  int *p = 0;  // modernize-use-nullptr
  if (w->size_ > 42) f();
  return *p;
}
"""


def test_report_matches_clang_tidys_own_export(tmp_path):
    (tmp_path / "a.cpp").write_text(SOURCE, "utf-8")
    checks = (
        "-*,clang-diagnostic-*,clang-analyzer-core.*,*-magic-numbers,google-explicit-constructor,modernize-use-nullptr"
    )
    log = subprocess.run(
        [get_executable("clang-tidy"), f"--checks={checks}", "--warnings-as-errors=modernize-*", "--use-color"]
        + ["--export-fixes=found.yaml", "a.cpp", "--", "-std=c++17", "-Wall"],
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        check=False,
    ).stdout
    report = subprocess.run(
        [sys.executable, "-m", "clang_html", "-", "-o", "-"], input=log, stdout=subprocess.PIPE, check=True
    ).stdout.decode()
    shown = sorted(re.findall(r'<article class="(\w+)" data-checks="([^" ]+)', report))
    assert shown == [
        ("error", "modernize-use-nullptr"),
        ("warning", "clang-analyzer-core.NullDereference"),
        ("warning", "clang-diagnostic-deprecated-declarations"),
        ("warning", "clang-diagnostic-unused-variable"),
        ("warning", "cppcoreguidelines-avoid-magic-numbers"),
        ("warning", "cppcoreguidelines-avoid-magic-numbers"),
        ("warning", "google-explicit-constructor"),
    ]
    exported = re.findall(r"^  - DiagnosticName: +(\S+)", (tmp_path / "found.yaml").read_text("utf-8"), re.MULTILINE)
    assert sorted(exported) == sorted(check for _, check in shown)
