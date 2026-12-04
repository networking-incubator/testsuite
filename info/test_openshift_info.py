"""Collects and logs OpenShift cluster version info, when running against an
OpenShift cluster.

Separate from test_sut_info.py: that module covers the operator itself
(install-method and platform agnostic), while this one is purely about the
platform underneath it, and only applies there. Skipped - not failed - on a
plain Kubernetes cluster, since the absence of a ClusterVersion resource just
means this isn't OpenShift, not a problem with the SUT.
"""

import logging

import pytest
from kubernetes.client.rest import ApiException


logger = logging.getLogger(__name__)

CLUSTER_VERSION_GROUP = "config.openshift.io"
CLUSTER_VERSION_VERSION = "v1"
CLUSTER_VERSION_PLURAL = "clusterversions"
CLUSTER_VERSION_NAME = "version"


def test_openshift_cluster_version(k8s_custom_api):
    try:
        cluster_version = k8s_custom_api.get_cluster_custom_object(
            CLUSTER_VERSION_GROUP,
            CLUSTER_VERSION_VERSION,
            CLUSTER_VERSION_PLURAL,
            CLUSTER_VERSION_NAME,
        )
    except ApiException as exc:
        if exc.status == 404:
            pytest.skip("not an OpenShift cluster: no ClusterVersion resource found")
        raise

    spec = cluster_version.get("spec", {})
    status = cluster_version.get("status", {})
    desired = status.get("desired", {})
    history = status.get("history", [])
    completed = next((h for h in history if h.get("state") == "Completed"), {})

    logger.info("-" * 66)
    logger.info(" SUT identifiers: OpenShift cluster")
    logger.info("-" * 66)
    logger.info("  cluster ID       : %s", status.get("clusterID", "<unknown>"))
    logger.info("  channel          : %s", spec.get("channel", "<unknown>"))
    logger.info("  desired version  : %s", desired.get("version", "<unknown>"))
    logger.info("  desired image    : %s", desired.get("image", "<unknown>"))
    logger.info("  last completed   : %s", completed.get("version", "<unknown>"))
    logger.info("  completed at     : %s", completed.get("completionTime", "<unknown>"))
    logger.info("-" * 66)

    assert desired.get("version"), "could not determine the OpenShift cluster version"
