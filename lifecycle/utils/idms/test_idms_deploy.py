"""Deploy an ImageDigestMirrorSet (IDMS) to override pull locations.

Utility test, not a correctness check of the operator itself: it lets a CI
pipeline point image references (the operator image, the bundle image, ...)
at an alternate build location or mirror, supplied via env vars (see
conftest.py), before test_operatorsdk_install.py pulls them, and tear the
mirror back down afterwards with test_idms_undeploy.py.

IDMS changes are picked up by the node's CRI-O/container runtime config,
which is why this applies the object and then waits for MachineConfigPool
rollout rather than just asserting the API object was created.
"""


def _render_idms(name, mirrors):
    lines = [
        "apiVersion: config.openshift.io/v1",
        "kind: ImageDigestMirrorSet",
        "metadata:",
        f"  name: {name}",
        "spec:",
        "  imageDigestMirrors:",
    ]
    for source, mirror in mirrors:
        lines.append(f"  - source: {source}")
        lines.append("    mirrors:")
        lines.append(f"    - {mirror}")
    return "\n".join(lines) + "\n"


def test_idms_deploy(run_cli, idms_name, idms_mirrors):
    manifest = _render_idms(idms_name, idms_mirrors)
    result = run_cli("kubectl", "apply", "-f", "-", input=manifest)
    assert result.returncode == 0, f"kubectl apply of IDMS failed: {result.stderr}"


def test_machineconfigpools_updated(run_cli):
    # Applying an IDMS rolls out a MachineConfig update to every pool; nodes
    # reboot to pick up the new /etc/containers/registries.conf, which is why
    # this needs a generous timeout rather than a quick readiness probe.
    result = run_cli(
        "kubectl",
        "wait",
        "mcp",
        "--all",
        "--for=condition=Updated",
        "--timeout=600s",
        timeout=630,
    )
    assert result.returncode == 0, f"MachineConfigPools did not roll out in time: {result.stderr}"
