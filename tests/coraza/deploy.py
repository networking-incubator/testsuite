"""Deploy the coraza example app + WAF for manual/exploratory testing
(tests/coraza/deploy.py).

Not test_*.py/*_test.py, so bare `pytest`/`make test` never discovers it and
it never runs as part of the normal suite - only an explicit
`pytest tests/coraza/deploy.py` does. Builds on exactly the same fixtures
(coraza_namespace, deployed_app, deployed_waf, gateway_url,
waf_enforcement_probe) every test under tests/coraza/engine and
tests/coraza/rules already builds on - see conftest.py - so what gets stood
up here is identical to what every automated test in this package runs
against.

Deliberately leaves the deployment running once this exits: there's nothing
here to tear it down, that's tests/coraza/undeploy.py's job - run it
explicitly once you're done poking at this by hand. Re-running this (e.g. to
print the URL again) is safe: coraza_namespace/deployed_app/deployed_waf are
all idempotent (kubectl apply, ensure_namespace) and reuse what's already
there rather than recreating it.

coraza_namespace (see conftest.py) tears its namespace down at the end of
the package run unless --keep-resources/KEEP_RESOURCES was passed - which,
run on its own, this module always is. keep_resources is overridden below
to always report True here, so the namespace survives regardless of how
this is invoked.

Run with -s (or --log-cli-level=info) to actually see the printed
namespace/URL below - pytest captures stdout by default.
"""

import logging

import pytest


logger = logging.getLogger(__name__)


@pytest.fixture(scope="session")
def keep_resources():
    """Override tests/conftest.py's --keep-resources-gated fixture: this
    module's whole point is to leave the deployment running, so it must not
    depend on the caller remembering to pass --keep-resources themselves.
    """
    return True


def test_deployed(deployed_waf, gateway_url):
    logger.info("coraza namespace: %s", deployed_waf)
    logger.info("protected gateway URL: %s", gateway_url)
    print(f"\nNamespace: {deployed_waf}")
    print(f"Protected gateway URL: {gateway_url}")
    print("WAF enforcement confirmed (unless --no-waf-enforcement-probe was passed).")
    print("Deployment left running - run `pytest tests/coraza/undeploy.py` when done.")
