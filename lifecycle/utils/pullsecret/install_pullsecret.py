"""Merge registry credentials into the cluster's global pull secret
(openshift-config/pull-secret).

Utility test, not a correctness check: adds credentials for a registry the
images actually live on (by default registry.stage.redhat.io, pre-GA) into
the cluster-wide pull secret every node already uses, so kubelet pulls
succeed without touching any per-namespace Secret/ServiceAccount.

This must be a MERGE, not a replace: openshift-config/pull-secret already
carries credentials the cluster installer provisioned it with
(registry.redhat.io, quay.io, cloud.openshift.com, ...) - see
_lifecycle.py's set_dockerconfigjson.

Credentials come from WAF_PULL_SECRET_FILE (see conftest.py), the same kind
of .dockerconfigjson `podman login <registry>` produces
(`cat "${XDG_RUNTIME_DIR}/containers/auth.json" > pull-secret.json`). Every
entry in its "auths" is merged in, not just pullsecret_registry (that's only
the documented default).

Patching openshift-config/pull-secret is picked up cluster-wide by kubelet,
so this waits for a MachineConfigPool rollout afterward, same as
../idms/install_idms.py.
"""

import json

from _lifecycle import get_dockerconfigjson, set_dockerconfigjson, wait_machineconfigpools_updated


def test_pullsecret_merged(run_cli, pullsecret_name, pullsecret_namespace, pullsecret_file):
    cluster_config = get_dockerconfigjson(run_cli, pullsecret_name, pullsecret_namespace)

    with open(pullsecret_file) as f:
        new_config = json.load(f)

    cluster_config["auths"] = {
        **cluster_config.get("auths", {}),
        **new_config.get("auths", {}),
    }
    set_dockerconfigjson(run_cli, pullsecret_name, pullsecret_namespace, cluster_config)


def test_machineconfigpools_updated(run_cli):
    wait_machineconfigpools_updated(run_cli)
