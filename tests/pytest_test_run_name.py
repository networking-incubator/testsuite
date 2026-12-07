"""pytest plugin: --test-run-name <name> names this run's reports after
<name>, instead of remembering to pass
--html/--junitxml/--log-file/--log-file-level/--self-contained-html
separately every time (compare plans/smoke_*.sh, which does the equivalent
by hand in shell). See pytest_live.py for live CLI feedback (--log-cli-level/
-v), a separate, orthogonal concern.

With --test-run-name=foo, this is equivalent to adding:
  --html=reports/foo.html --self-contained-html --css=pytest_html_dark.css
  --junitxml=reports/junit-foo.xml
  --log-file=reports/foo.log
  --log-file-level=info
(reports/ is created if missing.) Any of those given explicitly on the
command line always wins - nothing here overrides an explicit choice. The
dark --css is only added when --html itself is also being injected, so an
explicit --html keeps pytest-html's default style unless --css is passed too.

Injects the equivalent flags into the raw command line before pytest parses
it (pytest_load_initial_conftests), the same mechanism `addopts` itself uses
- not pytest_configure, since by then plugins like pytest-html and
_pytest.logging have already read the options they care about from
config.option and built their file handlers accordingly; mutating
config.option afterward is not guaranteed to reach them.

Registered globally via -p in pyproject.toml's addopts, same as
pytest_test_markers.py - see that module's docstring for why a conftest.py
doesn't work for something cross-cutting like this.
"""

import os


REPORTS_DIR = ".reports"
DARK_CSS = os.path.join(os.path.dirname(__file__), "pytest_html_dark.css")


def pytest_addoption(parser):
    parser.addoption(
        "--test-run-name",
        default=os.environ.get("TEST_RUN_NAME"),
        help="Test run name. When set, names this run's reports "
        f"{REPORTS_DIR}/<name>.html, {REPORTS_DIR}/junit-<name>.xml, and "
        f"{REPORTS_DIR}/<name>.log, and raises --log-file-level to at least "
        "info - unless the matching option is already given explicitly, "
        "which always wins. Falls back to the TEST_RUN_NAME env var.",
    )


def _option_given(args, *flags):
    """True if any of `flags` (e.g. "--html") is already present in `args`,
    as its own token ("--flag value") or as a "--flag=value" prefix.
    """
    return any(a == flag or a.startswith(flag + "=") for a in args for flag in flags)


def _test_run_name_from_args(args):
    for i, arg in enumerate(args):
        if arg == "--test-run-name" and i + 1 < len(args):
            return args[i + 1]
        if arg.startswith("--test-run-name="):
            return arg.split("=", 1)[1]
    return None


def pytest_load_initial_conftests(args):
    test_run_name = _test_run_name_from_args(args) or os.environ.get("TEST_RUN_NAME")
    test_run_phase = os.environ.get("TEST_RUN_PHASE")
    if not test_run_name:
        return
    if test_run_phase:
        test_run_name = f"{test_run_name}__{test_run_phase}"

    os.makedirs(REPORTS_DIR, exist_ok=True)

    if not _option_given(args, "--html"):
        args.append(f"--html={REPORTS_DIR}/{test_run_name}.html")
        args.append("--self-contained-html")
        args.append("--showlocals")
        if not _option_given(args, "--css"):
            args.append(f"--css={DARK_CSS}")
    if not _option_given(args, "--junitxml", "--junit-xml"):
        args.append(f"--junitxml={REPORTS_DIR}/{test_run_name}.xml")
    if not _option_given(args, "--log-file"):
        args.append(f"--log-file={REPORTS_DIR}/{test_run_name}.log")
    if not _option_given(args, "--log-file-level"):
        args.append("--log-file-level=info")


def pytest_metadata(metadata, config):
    """Add this run's name to pytest-html's Environment table.

    pytest_metadata is pytest-metadata's own public hookspec for exactly
    this: other plugins/conftest.py files implementing it get called with
    its metadata dict already populated, to add to rather than replace.
    """
    test_run_name = config.getoption("--test-run-name")
    if test_run_name:
        metadata["Test Run Name"] = test_run_name


def pytest_report_header(config):
    test_run_name = config.getoption("--test-run-name")
    if test_run_name:
        return f"test run name: {test_run_name}"
    return None
