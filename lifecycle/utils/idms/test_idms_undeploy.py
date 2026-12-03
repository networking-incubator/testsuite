"""Remove the ImageDigestMirrorSet (IDMS) applied by test_idms_deploy.py."""


def test_idms_undeploy(run_cli, idms_name):
    result = run_cli("kubectl", "delete", "imagedigestmirrorset", idms_name, "--ignore-not-found")
    assert result.returncode == 0, f"kubectl delete of IDMS failed: {result.stderr}"


def test_machineconfigpools_updated(run_cli):
    # Removing the IDMS also rolls out a MachineConfig update (reverting
    # /etc/containers/registries.conf), so wait for that rollout to finish
    # before the namespace is torn down by test_operatorsdk_uninstall.py.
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
