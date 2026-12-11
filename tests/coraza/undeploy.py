"""Tear down the coraza example app + WAF deployed by deploy.py
(tests/coraza/undeploy.py).

Not test_*.py/*_test.py, so bare `pytest`/`make test` never discovers it -
only an explicit `pytest tests/coraza/undeploy.py` does. Deletes the
namespace directly, the same way lifecycle/*/uninstall.py tears down an
installed operator, rather than requesting deploy.py's coraza_namespace
fixture: that would re-apply and re-wait-for the whole deployment (it's all
idempotent) just to immediately delete it again.
"""

from coraza.conftest import NAMESPACE


def test_coraza_namespace_removed(run_cli):
    # --timeout bounds kubectl's own wait; a namespace can get stuck in
    # Terminating behind a dead finalizer/webhook (the waf-engine Engine's
    # network-policy-cleanup finalizer - see conftest.py's module docstring)
    # once the operator that served it is gone, which would otherwise hang
    # this step forever.
    result = run_cli(
        "kubectl",
        "delete",
        "namespace",
        NAMESPACE,
        "--ignore-not-found",
        "--timeout=60s",
        timeout=90,
    )
    assert result.returncode == 0, f"namespace deletion failed: {result.stderr}"
