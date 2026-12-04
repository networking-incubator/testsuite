"""Collects and logs the Kubernetes API server version info.

Separate from test_sut_info.py (the operator itself) and
test_openshift_info.py (OpenShift-specific): the API server's /version
endpoint exists on every Kubernetes cluster, OpenShift included, so unlike
the OpenShift module there's nothing to skip here.
"""

import logging


logger = logging.getLogger(__name__)


def test_kubernetes_version(k8s_version_api):
    version = k8s_version_api.get_code()

    logger.info("-" * 66)
    logger.info(" SUT identifiers: Kubernetes API server")
    logger.info("-" * 66)
    logger.info("  git version  : %s", version.git_version)
    logger.info("  major.minor  : %s.%s", version.major, version.minor)
    logger.info("  platform     : %s", version.platform)
    logger.info("  build date   : %s", version.build_date)
    logger.info("  go version   : %s", version.go_version)
    logger.info("-" * 66)

    assert version.git_version, "could not determine the Kubernetes API server version"
