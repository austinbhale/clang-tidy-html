# clang-html

Turns the output of LLVM's linter, [clang-tidy](https://clang.llvm.org/extra/clang-tidy/), into one HTML report. [See an example](https://austinbhale.com/clang-tidy-html/examples/clang.html).

![Downloads](https://static.pepy.tech/personalized-badge/clang-html?period=total&units=international_system&left_color=black&right_color=blue&left_text=Downloads)

## Getting started

```
python -m pip install clang-html
clang-tidy "-checks=*" file.cpp > tidy.log
clang-tidy-html tidy.log
```

This writes `clang.html`. It is a single file that needs no internet connection, so you can share it or keep it as a CI artifact.

Jenkins blocks scripts and styles in archived pages. The report is readable there, but plain and without the filter. Setting a [resource root URL](https://www.jenkins.io/doc/book/security/user-content/) in Jenkins brings the full page back.

In the report you can:

- choose a check to see its warnings and open its documentation
- filter by file, message or check
- star the checks you want to come back to (your browser remembers the stars for each report)
- read the original log

It works with the output of `clang-tidy`, `run-clang-tidy` and Visual Studio, and with compiler warnings and custom checks. A warning that clang-tidy prints several times, such as one in a shared header, is listed once. The summary counts the others as repeats.

## Options

```
clang-tidy-html [-o OUT] [-d URL] file
```

| Option | Meaning |
|---|---|
| `file` | The log to read, or `-` for standard input |
| `-o`, `--out` | The report to write, or `-` for standard output. The default is `clang.html`. |
| `-d`, `--checks_dict_url` | Link to the documentation of another LLVM version, such as `https://releases.llvm.org/18.1.8/tools/clang/tools/extra/docs/clang-tidy/checks/list.html` |

The exit code is 0 when the report was written, 1 when a file could not be read or written, and 2 for a mistake in the options. Warnings in the log do not change it.

`python -m clang_html` does the same as `clang-tidy-html`. From Python:

```
>>> from clang_html import clang_tidy_visualizer
>>> clang_tidy_visualizer("tidy.log", "clang.html")
'1 error and 5 warnings from 6 checks, plus 2 repeats'
```

## Installing clang-tidy

Use `sudo apt install clang-tidy` on Debian and Ubuntu, or `python -m pip install clang-tidy` anywhere. If clang-tidy says "No compilation database found", see [how to create one](https://clang.llvm.org/docs/JSONCompilationDatabase.html).

## Upgrading from 1.x

- **Counts change.** 1.x missed compiler warnings, custom checks and checks that LLVM has since removed. It also counted check names that only appeared in commands, file paths or code.
- **Python 3.9 or newer is required.** On older versions, pip installs 1.6.1.
- **`clang-tidy-checks.py` is no longer written.** Run `clang-tidy "-checks=*" --list-checks` for the list in your version.
- **Nothing is downloaded.** `-d` only changes where the documentation links point.
- **Exit codes changed.** Unreadable files give 1 and mistakes in the options give 2. `--help` gives 0.
- **Stars replace the "Warning" and "Danger" marks.** Marks made in a 1.x report do not carry over.

## Development

This needs pip 25.1 or newer.

```
python -m pip install -e . --group test --group browser --group lint
playwright install chromium
pytest
ruff check
ruff format
```

To release, change `version` in `pyproject.toml`, merge that, then push a matching tag such as `v2.0.0`. The release workflow tests the package, publishes it to PyPI and creates the GitHub release.

## Authors

**Austin Hale** and [contributors](https://github.com/austinbhale/clang-tidy-html/graphs/contributors)

## License

MIT. See [LICENSE](https://github.com/austinbhale/clang-tidy-html/blob/master/LICENSE).
