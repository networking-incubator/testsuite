"""pytest plugin: --live enables live CLI feedback, instead of remembering
to pass --log-cli-level=info -v (and drop the default -q) separately every
time.

addopts defaults to -q plus log_file_level=info (see pyproject.toml): a
normal run stays quiet on the terminal and only logs to the file/report.
--live flips that around for interactive use - raising --log-cli-level to at
least info so log records print as they happen, and switching from -q to -v
so per-test names/results print too, instead of just dots.

With --live, this is equivalent to:
  - adding --log-cli-level=info, unless --log-cli-level is already given
    explicitly, which always wins
  - unconditionally removing every -q/--quiet/-qq/... already in the command
    line (including the addopts default - the two can't be told apart once
    merged, so --live always wins over -q, explicit or not) and adding -v,
    unless -v/-vv/--verbose is already present, which is left alone

Injects/strips these in the raw command line before pytest parses it
(pytest_load_initial_conftests), the same mechanism `addopts` itself uses -
see pytest_test_run_name.py's docstring for why this isn't done in
pytest_configure instead.

Registered globally via -p in pyproject.toml's addopts, same as
pytest_test_markers.py / pytest_test_run_name.py - see pytest_test_markers.py's
docstring for why a conftest.py doesn't work for something cross-cutting
like this.
"""

import os
import re


def pytest_addoption(parser):
    parser.addoption(
        "--live",
        action="store_true",
        default=os.environ.get("LIVE", "").lower() in ("1", "true", "yes"),
        help="Show live progress on the CLI: raises --log-cli-level to at "
        "least info (unless already given explicitly) and always switches "
        "-q to -v (even an explicit -q, since it can't be told apart from "
        "the default once merged with addopts). Falls back to the LIVE env "
        "var.",
    )


def _option_given(args, *flags):
    """True if any of `flags` (e.g. "--log-cli-level") is already present in
    `args`, as its own token ("--flag value") or as a "--flag=value" prefix.
    """
    return any(a == flag or a.startswith(flag + "=") for a in args for flag in flags)


def pytest_load_initial_conftests(args):
    live = "--live" in args or os.environ.get("LIVE", "").lower() in ("1", "true", "yes")
    if not live:
        return

    if not _option_given(args, "--log-cli-level"):
        args.append("--log-cli-level=info")

    verbose_given = any(re.fullmatch(r"-v+", a) or a == "--verbose" for a in args)
    args[:] = [a for a in args if not (re.fullmatch(r"-q+", a) or a == "--quiet")]
    if not verbose_given:
        args.append("-v")
