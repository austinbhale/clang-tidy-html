"""The report in a real browser, opened from disk. Any network request or script error fails the test."""

from html import escape
from pathlib import Path

import pytest

from clang_html.log_parser import parse
from clang_html.report import render

sync_api = pytest.importorskip("playwright.sync_api", reason="needs the browser dependency group")
expect = sync_api.expect
LOG = (Path(__file__).parent / "logs" / "clang-tidy-23.log").read_text("utf-8")


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def open_report(browser, tmp_path):
    contexts, problems = [], []

    def open_report(log=LOG, name="clang.html", anchor="", **options):
        report = tmp_path / name
        report.write_text(render(parse(log), log), "utf-8")
        if not contexts:
            contexts.append(browser.new_context(**options))
        page = contexts[0].new_page()
        page.on("request", lambda request: request.url.startswith("file:") or problems.append(request.url))
        page.on("pageerror", lambda error: problems.append(error))
        page.on("console", lambda message: message.type == "error" and problems.append(message.text))
        page.on("dialog", lambda dialog: (problems.append(dialog.message), dialog.dismiss()))
        page.goto(report.as_uri() + anchor)
        return page

    yield open_report
    for context in contexts:
        context.close()
    assert problems == []


def serve(browser, body, policy=""):
    page = browser.new_page()
    headers = {"Content-Type": "text/html; charset=utf-8", "Content-Security-Policy": policy}
    page.route("http://ci.test/*", lambda route: route.fulfill(body=body, headers=headers))
    page.goto("http://ci.test/clang.html")
    return page


def choose(page, name):
    page.get_by_role("navigation").get_by_role("link", name=name).click()


def warnings(page):
    return page.locator("article:visible")


def test_opens_on_all_warnings(open_report):
    page = open_report()
    expect(warnings(page)).to_have_count(12)
    expect(page.get_by_role("status")).to_have_text("Showing 12 of 12")
    expect(page.locator("#log-text")).to_be_hidden()
    expect(page.get_by_role("group", name="Mark this check")).to_be_hidden()
    expect(page.get_by_role("link", name="List of all checks")).to_have_attribute(
        "href", "https://clang.llvm.org/extra/clang-tidy/checks/list.html"
    )


def test_choosing_a_check(open_report):
    page = open_report()
    choose(page, "readability-magic-numbers 3")
    expect(page.get_by_role("heading", level=2)).to_have_text("readability-magic-numbers")
    expect(page.locator("nav [aria-current=true]")).to_have_text("readability-magic-numbers 3")
    expect(warnings(page)).to_have_count(3)
    expect(page.get_by_role("link", name="Documentation")).to_have_attribute(
        "href", "https://clang.llvm.org/extra/clang-tidy/checks/readability/magic-numbers.html"
    )
    page.go_back()
    expect(warnings(page)).to_have_count(12)


def test_check_without_documentation(open_report):
    page = open_report("a.cpp:1:1: warning: x [company-style]\n", anchor="#check-company-style")
    expect(page.get_by_role("heading", level=2)).to_have_text("company-style")
    expect(page.locator("#docs")).to_be_hidden()


def test_address_opens_a_check_with_symbols_in_its_name(open_report):
    log = "a.cpp:1:1: warning: x [clang-diagnostic-#warnings]\na.cpp:2:1: warning: y [clang-diagnostic-c++17-extensions]\n"
    page = open_report(log, anchor="#check-clang-diagnostic-%23warnings")
    expect(warnings(page)).to_contain_text("a.cpp:1:1")
    choose(page, "clang-diagnostic-c++17-extensions")
    expect(warnings(page)).to_contain_text("a.cpp:2:1")


def test_checks_named_like_the_other_views(open_report):
    page = open_report("a.cpp:1:1: warning: x [all]\na.cpp:2:1: warning: y [log]\n")
    choose(page, "all 1")
    expect(warnings(page)).to_have_count(1)
    expect(warnings(page)).to_contain_text("a.cpp:1:1")
    choose(page, "log 1")
    expect(warnings(page)).to_contain_text("a.cpp:2:1")
    choose(page, "Original log")
    expect(page.locator("#log-text")).to_be_visible()
    choose(page, "All warnings 2")
    expect(warnings(page)).to_have_count(2)


def test_original_log(open_report):
    page = open_report()
    choose(page, "Original log")
    expect(page.locator("#log-text")).to_have_text(LOG)
    expect(warnings(page)).to_have_count(0)
    expect(page.get_by_role("heading", level=2)).to_have_text("Original log")
    expect(page.get_by_role("searchbox")).to_be_hidden()


@pytest.mark.parametrize(
    "anchor, start", [("#log", "#log-text"), ("#check-readability-magic-numbers", "article:visible")]
)
@pytest.mark.parametrize("width", [1280, 390])
def test_bar_does_not_cover_the_start(open_report, anchor, start, width):
    page = open_report(anchor=anchor, viewport={"width": width, "height": 600})
    bar, first = page.locator("#bar").bounding_box(), page.locator(start).first.bounding_box()
    assert first["y"] >= bar["y"] + bar["height"]


def test_skipping_the_checks_keeps_the_view(open_report):
    page = open_report(anchor="#check-modernize-use-nullptr")
    page.get_by_role("link", name="Skip to the warnings").press("Enter")
    expect(page).to_have_url(page.url.partition("#")[0] + "#main")
    expect(warnings(page)).to_have_count(1)


def test_filter(open_report):
    page = open_report()
    box = page.get_by_role("searchbox")
    box.fill("WIDGET.h")
    expect(warnings(page)).to_have_count(3)
    expect(page.get_by_role("status")).to_have_text("Showing 3 of 12")
    expect(page.get_by_role("navigation").get_by_role("listitem")).to_have_text(
        [
            "All warnings 3",
            "cppcoreguidelines-avoid-magic-numbers 1",
            "readability-magic-numbers 1",
            "google-explicit-constructor 1",
            "readability-make-member-function-const 1",
            "Original log",
        ],
        use_inner_text=True,
    )
    choose(page, "readability-magic-numbers 1")
    expect(page.get_by_role("status")).to_have_text("Showing 1 of 3")
    box.fill("constant a.cpp:8")
    expect(warnings(page)).to_contain_text("10 is a magic number")
    box.fill("no such text")
    expect(page.get_by_text("No warnings to show")).to_be_visible()
    box.fill("")
    expect(warnings(page)).to_have_count(3)


def test_filter_keeps_checks_that_only_have_notes(open_report):
    page = open_report("a.cpp:1:1: note: x [misc-x]\nb.cpp:1:1: note: y [misc-y]\n")
    page.get_by_role("searchbox").fill("a.cpp")
    expect(page.get_by_role("navigation").get_by_role("link")).to_have_text(
        ["All warnings 0", "misc-x 0", "Original log"]
    )


def test_marks_are_kept_for_this_report_only(open_report):
    page = open_report(anchor="#check-modernize-use-nullptr")
    danger, warning = (page.get_by_role("button", name=name, exact=True) for name in ("Danger", "Warning"))
    warning.click()
    danger.click()
    page.reload()
    expect(danger).to_have_attribute("aria-pressed", "true")
    expect(warning).to_have_attribute("aria-pressed", "false")
    marked = page.locator("nav [data-mark=danger]")
    expect(marked).to_have_count(1)
    expect(marked).to_contain_text("modernize-use-nullptr")

    other = open_report(name="other.html")
    expect(other.locator("nav [data-mark=danger]")).to_have_count(0)

    danger.click()
    expect(marked).to_have_count(0)
    danger.click()
    page.get_by_role("button", name="Clear all marks").click()
    page.reload()
    expect(marked).to_have_count(0)


def test_works_where_storage_is_blocked(browser):
    page = serve(browser, render(parse(LOG), LOG), "sandbox allow-scripts")
    with pytest.raises(sync_api.Error, match="(?i)secur|denied|sandbox"):
        page.evaluate("localStorage")
    choose(page, "modernize-use-nullptr 1")
    expect(warnings(page)).to_have_count(1)
    danger = page.get_by_role("button", name="Danger")
    danger.click()
    expect(danger).to_have_attribute("aria-pressed", "true")
    page.close()


def test_check_links_work_with_jenkins_default_policy(browser):
    """It blocks scripts and styles."""
    policy = "sandbox allow-same-origin; default-src 'none'; img-src 'self'; style-src 'self';"
    page = serve(browser, render(parse(LOG), LOG), policy)
    page.set_viewport_size({"width": 1000, "height": 300})
    expect(warnings(page)).to_have_count(12)
    first = page.get_by_role("heading", name="7 is a magic number")
    expect(first).not_to_be_in_viewport()
    choose(page, "readability-magic-numbers 3")
    expect(first).to_be_in_viewport()
    page.close()


def test_check_links_work_in_an_embedded_preview(browser):
    """Azure DevOps shows reports in this kind of frame."""
    page = serve(browser, f'<iframe srcdoc="{escape(render(parse(LOG), LOG))}" width="1000" height="600"></iframe>')
    report = page.frame_locator("iframe")
    choose(report, "modernize-use-nullptr 1")
    expect(report.get_by_role("heading", level=2)).to_have_text("modernize-use-nullptr")
    expect(warnings(report)).to_have_count(1)
    page.close()


def test_marks_in_an_embedded_preview_are_not_kept(browser):
    """Every embedded report has the same address, so saved marks would show up in all of them."""
    page = serve(browser, f'<iframe srcdoc="{escape(render(parse(LOG), LOG))}" width="1000" height="600"></iframe>')
    report = page.frame_locator("iframe")
    choose(report, "modernize-use-nullptr 1")
    report.get_by_role("button", name="Danger").click()
    marked = report.locator("nav [data-mark=danger]")
    expect(marked).to_have_count(1)
    page.reload()
    expect(warnings(report)).to_have_count(12)
    expect(marked).to_have_count(0)
    page.close()


def test_hiding_the_checks(open_report):
    page = open_report()
    page.get_by_role("button", name="Hide checks").click()
    expect(page.get_by_role("navigation")).to_be_hidden()
    page.get_by_role("button", name="Show checks").click()
    expect(page.get_by_role("navigation")).to_be_visible()


def test_log_cannot_run_scripts(open_report):
    attack = "<img src=x onerror=alert(1)></pre></script><script>alert(2)</script>"
    log = f"{attack}/a.cpp:1:1: warning: {attack} [misc-x]\n  {attack}\na.cpp:1:1: warning: x ['\"><svg/onload=alert(3)>-x]\n"
    page = open_report(log, anchor="#check-misc-x")
    expect(warnings(page)).to_contain_text(attack)
    choose(page, "Original log")
    expect(page.locator("#log-text")).to_have_text(log)


@pytest.mark.parametrize("anchor", ["#all", "#check-cppcoreguidelines-avoid-magic-numbers", "#log"])
def test_fits_a_phone(open_report, anchor):
    page = open_report(anchor=anchor, viewport={"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_readable_without_javascript(open_report):
    page = open_report(java_script_enabled=False)
    expect(warnings(page)).to_have_count(12)
    expect(page.locator("#log-text")).to_be_visible()
    expect(page.get_by_role("button")).to_have_count(0)


def test_log_without_warnings(open_report):
    page = open_report("make: Nothing to be done for 'all'.\n")
    expect(page.get_by_text("No warnings to show")).to_be_visible()
    choose(page, "Original log")
    expect(page.locator("#log-text")).to_contain_text("Nothing to be done")
