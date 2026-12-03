"""Log the ImageDigestMirrorSet config currently applied to the cluster.

Utility test, not a correctness check: a quick way to confirm (e.g. in CI
logs, or interactively with `--log-cli-level=info`) exactly what mirror
config is in effect before/after test_idms_deploy.py / test_idms_undeploy.py,
or to debug a pull failure against the wrong registry. Logged at INFO
(unlike run_cli's own DEBUG-level stdout dump) so it shows up without
needing --log-cli-level=debug.
"""

import logging


logger = logging.getLogger(__name__)


def test_idms_query(run_cli, idms_name):
    result = run_cli("kubectl", "get", "imagedigestmirrorset", idms_name, "-o", "yaml")
    assert result.returncode == 0, f"kubectl get IDMS failed: {result.stderr}"
    logger.info("current IDMS %s:\n%s", idms_name, result.stdout)


def test_idms_query_all(run_cli):
    # Other IDMS objects (e.g. ones a cluster admin applied independently of
    # these tests) also affect what gets pulled, so log the full picture too.
    result = run_cli("kubectl", "get", "imagedigestmirrorset", "-o", "yaml")
    assert result.returncode == 0, f"kubectl get IDMS failed: {result.stderr}"
    logger.info("all IDMS objects on cluster:\n%s", result.stdout)
