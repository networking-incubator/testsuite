"""Shared steps for install_pullsecret.py, query_pullsecret.py, and
uninstall_pullsecret.py (lifecycle/utils/pullsecret).

Not a test module itself (no test_ prefix), so pytest never collects it
directly.
"""

import base64
import json
import logging


logger = logging.getLogger(__name__)

MCP_ROLLOUT_TIMEOUT = "600s"
MCP_ROLLOUT_TIMEOUT_SUBPROCESS = 630


def get_dockerconfigjson(run_cli, name, namespace):
    """Read and base64-decode a kubernetes.io/dockerconfigjson Secret's
    `.dockerconfigjson` key, returning its parsed `{"auths": {...}}` dict.

    Bracket notation (`.data['\\.dockerconfigjson']`) rather than
    `.data.\\.dockerconfigjson`: both work, but the bracket form reads less
    ambiguously next to the field's own literal dot.
    """
    result = run_cli(
        "kubectl",
        "get",
        "secret",
        name,
        "-n",
        namespace,
        "-o",
        "jsonpath={.data['\\.dockerconfigjson']}",
    )
    assert result.returncode == 0, f"failed to read secret {name} in {namespace}: {result.stderr}"
    return json.loads(base64.b64decode(result.stdout))


def set_dockerconfigjson(run_cli, name, namespace, config):
    """Patch a kubernetes.io/dockerconfigjson Secret's `.dockerconfigjson`
    key to config, re-encoded.

    A merge patch on just this one key - never `kubectl apply`/`create` of a
    whole new Secret object, which would risk dropping unrelated metadata
    (labels, annotations, owner references) other components may have set on
    it.
    """
    encoded = base64.b64encode(json.dumps(config).encode()).decode()
    patch = json.dumps({"data": {".dockerconfigjson": encoded}})
    result = run_cli(
        "kubectl", "patch", "secret", name, "-n", namespace, "--type=merge", "-p", patch
    )
    assert result.returncode == 0, f"failed to patch secret {name} in {namespace}: {result.stderr}"


def wait_machineconfigpools_updated(run_cli):
    """Wait for every MachineConfigPool to report Updated after a global
    pull secret change.

    The Machine Config Operator syncs openshift-config/pull-secret out to
    every node's /var/lib/kubelet/config.json, which briefly cycles node
    "Working"/"Updated" status even though (unlike an ImageDigestMirrorSet -
    see ../idms) it doesn't actually reboot nodes. Same
    `kubectl wait mcp --all --for=condition=Updated` ../idms/install_idms.py
    already uses, to confirm the rollout actually finished rather than racing
    a cluster that hasn't caught up yet.
    """
    result = run_cli(
        "kubectl",
        "wait",
        "mcp",
        "--all",
        "--for=condition=Updated",
        f"--timeout={MCP_ROLLOUT_TIMEOUT}",
        timeout=MCP_ROLLOUT_TIMEOUT_SUBPROCESS,
    )
    assert result.returncode == 0, f"MachineConfigPools did not roll out in time: {result.stderr}"
