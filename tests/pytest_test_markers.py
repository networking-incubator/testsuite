"""pytest plugin: logs a marker line for each test's setup/call/teardown
phase, with the test's nodeid, so --log-file output can be split per test
instead of being one continuous, unattributed stream.

A plain module registered via `-p` in pyproject.toml's addopts, not a
conftest.py: conftest.py hook/fixture registration follows directory
ancestry, and sanity/lifecycle/reproducers/scenarios/info all deliberately
live outside tests/ with no shared ancestor conftest.py - `-p` applies
session-wide regardless of which directory pytest is pointed at. Importable
as a bare module because `pythonpath = ["tests"]` puts tests/ on sys.path,
same as waf_api.py/http_constants.py/k8s_helpers.py.
"""

import logging


logger = logging.getLogger("pytest.phase")


def pytest_runtest_setup(item):
    logger.info("----- setup %s -----", item.nodeid)


def pytest_runtest_call(item):
    logger.info("----- call %s -----", item.nodeid)


def pytest_runtest_teardown(item):
    logger.info("----- teardown %s -----", item.nodeid)
