import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from clang_html.log_parser import parse
from clang_html.report import ansi_to_html, docs_link, render, summary

LOGS = Path(__file__).parent / "logs"
EXAMPLES = Path(__file__).parent.parent / "examples"
LATEST = "https://clang.llvm.org/extra/clang-tidy/checks/"
FLAGS = "https://clang.llvm.org/docs/DiagnosticsReference.html"
RELEASES = "https://releases.llvm.org"
RELEASE_PATH = "tools/clang/tools/extra/docs/clang-tidy/checks"


class Page(HTMLParser):
    """The parts of a report that a browser would build from it."""

    def __init__(self, html):
        super().__init__()
        self.tags, self.urls, self.counts, self.text = [], [], {}, {}
        self.open = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append(tag)
        self.urls += [(tag, name, value) for name, value in attrs.items() if name in ("href", "src", "data-docs")]
        if tag not in ("meta", "input", "link", "img", "br"):
            self.open.append(attrs.get("id") or attrs.get("class") or tag)

    def handle_endtag(self, tag):
        self.open.pop()

    def handle_data(self, data):
        for name in set(self.open):
            self.text[name] = self.text.get(name, "") + data


def saved(name):
    log = (LOGS / name).read_text("utf-8")
    return render(parse(log), log)


@pytest.mark.parametrize(
    "check, link",
    [
        ("readability-magic-numbers", LATEST + "readability/magic-numbers.html"),
        ("clang-analyzer-core.NullDereference", LATEST + "clang-analyzer/core.NullDereference.html"),
        ("clang-diagnostic-unused-variable", FLAGS + "#wunused-variable"),
        ("clang-diagnostic-c++17-extensions", FLAGS + "#wc-17-extensions"),
        ("clang-diagnostic-#warnings", FLAGS + "#w-warnings"),
        ("clang-diagnostic-error", None),
        ("hicpp-use-nullptr", f"{RELEASES}/22.1.0/{RELEASE_PATH}/hicpp/use-nullptr.html"),
        ("zircon-temporary-objects", f"{RELEASES}/23.1.0/{RELEASE_PATH}/zircon/temporary-objects.html"),
        ("company-style", None),
        ("Company_Style", None),
    ],
)
def test_docs_link(check, link):
    assert docs_link(check) == link


@pytest.mark.parametrize(
    "docs_url, link",
    [
        (f"{RELEASES}/14.0.0/{RELEASE_PATH}/list.html", f"{RELEASES}/14.0.0/{RELEASE_PATH}/hicpp-use-nullptr.html"),
        (f"{RELEASES}/18.1.8/{RELEASE_PATH}/list.html", f"{RELEASES}/18.1.8/{RELEASE_PATH}/hicpp/use-nullptr.html"),
        ("https://intranet/clang-tidy/checks/", "https://intranet/clang-tidy/checks/hicpp/use-nullptr.html"),
    ],
)
def test_docs_link_to_a_chosen_version(docs_url, link):
    assert docs_link("hicpp-use-nullptr", docs_url) == link


@pytest.mark.parametrize(
    "text, html",
    [
        ("\x1b[0;1;35mwarning: \x1b[0mtext", '<span class="bold c5">warning: </span>text'),
        (
            "\x1b[1mbold\x1b[31mred\x1b[22mplain red\x1b[39mnone",
            '<span class="bold">bold</span><span class="bold c1">red</span><span class="c1">plain red</span>none',
        ),
        ("\x1b[95mbright\x1b[m.", '<span class="c5">bright</span>.'),
        ("\x1b[32m^\n\x1b[0m |", '<span class="c2">^\n</span> |'),
        ("\x1b[32mnever closed", '<span class="c2">never closed</span>'),
        ("\x1b[01;35m\x1b[Kgcc\x1b[m\x1b[K", '<span class="bold c5">gcc</span>'),
        ("\x1b[38;5;1m256 colours\x1b[0m", "256 colours"),
        (r'puts("\033[31mred"); [31m', "puts(&quot;\\033[31mred&quot;); [31m"),
        ("a < b && c > d", "a &lt; b &amp;&amp; c &gt; d"),
    ],
)
def test_ansi_to_html(text, html):
    assert ansi_to_html(text) == html


WARNING = "a.cpp:1:1: warning: x [misc-x]\n"
ERROR = "a.cpp:2:1: error: y [misc-y,misc-z]\n"
NOTE = "a.cpp:3:1: note: z [altera-z]\n"


@pytest.mark.parametrize(
    "log, text",
    [
        ("", "0 warnings"),
        (WARNING, "1 warning from 1 check"),
        (WARNING + ERROR, "1 error and 1 warning from 3 checks"),
        (WARNING + ERROR + NOTE, "1 error, 1 warning and 1 note from 4 checks"),
        (ERROR * 3 + WARNING * 2, "1 error and 1 warning from 3 checks, plus 3 repeats"),
        ("".join(f"{n}{WARNING}" for n in range(1200)), "1,200 warnings from 1 check"),
    ],
    ids=["none", "one", "errors", "notes", "repeats", "thousands"],
)
def test_summary(log, text):
    assert summary(parse(log)) == text


def test_every_check_is_listed_with_its_count():
    page = Page(saved("clang-tidy-23.log"))
    assert page.tags.count("article") == 12
    assert " ".join(page.text["ul"].split()) == (
        "All results 12 "
        "cppcoreguidelines-avoid-magic-numbers 4 "
        "readability-braces-around-statements 3 "
        "readability-magic-numbers 3 "
        "clang-analyzer-core.NullDereference 1 "
        "clang-diagnostic-unused-variable 1 "
        "google-explicit-constructor 1 "
        "modernize-use-nullptr 1 "
        "readability-make-member-function-const 1 "
        "Original log"
    )


def test_ids_are_unique():
    ids = re.findall(' id="(.*?)"', saved("clang-tidy-23.log"))
    assert len(ids) == len(set(ids))


def test_every_link_says_what_it_does():
    skip, *links = re.findall("<a [^>]*>", saved("clang-tidy-23.log"))
    assert 'class="skip"' in skip  # this one is only shown to the keyboard
    assert [link for link in links if ' title="' not in link] == []


def test_checks_with_errors_are_listed_first():
    log = WARNING + WARNING.replace("a.cpp", "b.cpp") + ERROR + NOTE
    names = Page(render(parse(log), log)).text["ul"].split()
    assert names == [
        "All",
        "results",
        "4",
        "misc-y",
        "1",
        "misc-z",
        "1",
        "misc-x",
        "2",
        "altera-z",
        "1",
        "Original",
        "log",
    ]


def test_page_only_reaches_the_network_through_links():
    html = saved("clang-tidy-23.log")
    outside = {(tag, name) for tag, name, value in Page(html).urls if not value.startswith("#")}
    assert outside == {("a", "href"), ("a", "data-docs")}
    assert not re.search(r"url\(|@import|fetch\(|import\(", html)


def test_repeats_are_mentioned():
    assert saved("run-clang-tidy.log").count("<span>seen 2 times</span>") == 2


def test_notes_stand_out_in_a_log_without_colours():
    assert "\n<b>C:\\demo\\src\\b.cpp:3:3: note: </b>&#x27;p&#x27; initialized" in saved("clang-tidy-23.log")


def test_original_log_is_complete_and_readable():
    plain = (LOGS / "clang-tidy-23.log").read_text("utf-8")
    colored = "".join(f"\x1b[0;1;35m{line}\x1b[0m\n" for line in plain.splitlines())
    assert Page(render(parse(colored), colored)).text["log-text"] == plain


def test_log_text_cannot_add_markup():
    log = (
        "<img src=x>/<u>.cpp:1:1: warning: <script>alert(1)</script> $log ${checks} [misc-x]\n"
        "    1 | </pre></article><img src=x onerror=alert(1)>\n"
        "a.cpp:1:1: warning: x [misc-'\"><img src=x>]\n"
    )
    page = Page(render(parse(log), log))
    assert page.tags.count("script") == 1
    assert {"img", "u"}.isdisjoint(page.tags)
    assert page.text["log-text"] == log
    for text in ("<img src=x>/<u>.cpp:1:1", "<script>alert(1)</script> $log ${checks}", log.split("\n")[1]):
        assert text in page.text["warning"]


def test_published_example_is_current():
    log = (EXAMPLES / "sample.log").read_text("utf-8")
    current = (EXAMPLES / "clang.html").read_text("utf-8") == render(parse(log), log)
    assert current, "run: clang-tidy-html examples/sample.log -o examples/clang.html"
