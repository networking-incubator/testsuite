"""Example use of the deployment_logs fixture.

deployment_logs (tests/conftest.py) logs the deployment's pods' output
produced during the test at teardown, via logger.warning. That means it
shows up in pytest's "Captured log call" section whenever the test fails,
with no extra assertions needed here.

Requires --namespace and --deployment on the pytest command line; skipped
otherwise.
"""

import pytest


SQLI = "1' OR '1'='1"


@pytest.mark.attack
@pytest.mark.sqli
def test_blocked_sqli_is_logged(gateway_url, browser_session):
    resp = browser_session.get(
        f"{gateway_url}/greet",
        params={"name": SQLI},
        timeout=10,
    )
    assert resp.status_code == 403, (
        f"SQLi should be blocked (expected 403, got {resp.status_code})"
    )
