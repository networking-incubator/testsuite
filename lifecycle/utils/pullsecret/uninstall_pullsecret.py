"""Remove the registry credentials install_pullsecret.py added from the
cluster's global pull secret (openshift-config/pull-secret).

Only removes the keys present in WAF_PULL_SECRET_FILE's "auths" (re-read
here, nothing is persisted between runs) - never other credentials the
cluster's own unrelated pulls (registry.redhat.io, quay.io,
cloud.openshift.com, ...) still need.
"""

import json

from _lifecycle import get_dockerconfigjson, set_dockerconfigjson, wait_machineconfigpools_updated


def test_pullsecret_removed(run_cli, pullsecret_name, pullsecret_namespace, pullsecret_file):
    cluster_config = get_dockerconfigjson(run_cli, pullsecret_name, pullsecret_namespace)

    with open(pullsecret_file) as f:
        added_config = json.load(f)

    auths = cluster_config.get("auths", {})
    for registry in added_config.get("auths", {}):
        auths.pop(registry, None)
    cluster_config["auths"] = auths

    set_dockerconfigjson(run_cli, pullsecret_name, pullsecret_namespace, cluster_config)


def test_machineconfigpools_updated(run_cli):
    wait_machineconfigpools_updated(run_cli)
