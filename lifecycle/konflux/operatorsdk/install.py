"""OLM bundle install lifecycle test for the coraza-kubernetes-operator when
its bundle/operator images live in a Konflux build registry (e.g.
`image-rbac-proxy...`) rather than a public registry.

Unlike lifecycle/operatorsdk, a Konflux registry pull secret has to be
created in the target namespace up front, and - because OLM overwrites the
operator's own ServiceAccount once the CSV installs - re-attached to that
ServiceAccount after the fact. See _lifecycle.py and
../../../../test-bundle-no-catalog.md for the full story.

The waf operator blocks at startup waiting for Service Mesh's EnvoyFilter
CRD, and nothing in its OLM bundle declares that as a dependency yet; see
../../../../csv-required-istio-api.md. Run
../../misc/servicemesh/test_servicemesh_install.py first if that's not
already handled on this cluster.

Debugging info (Deployments, Pods, Pod details, relevant CRDs) that used to
be logged here moved to info/test_resources_info.py: it's install-method
agnostic and info/ is the suite's dedicated information-gathering module,
meant to run after any install - see that module and
csv-required-istio-api.md for why relevant CRDs matter here specifically.
"""

import pytest
from _lifecycle import (
    create_pull_secret,
    ensure_namespace,
    patch_default_sa_pull_secret,
    run_bundle_with_sa_fixup,
    wait_deployment_ready,
)


@pytest.fixture(scope="module", autouse=True)
def operatorsdk_namespace_exists(run_cli, operatorsdk_namespace):
    ensure_namespace(run_cli, operatorsdk_namespace)


@pytest.fixture(scope="module", autouse=True)
def konflux_pull_secret_exists(
    run_cli, operatorsdk_namespace, konflux_pull_secret_name, konflux_pull_secret_file
):
    create_pull_secret(
        run_cli, operatorsdk_namespace, konflux_pull_secret_name, konflux_pull_secret_file
    )


def test_default_sa_has_pull_secret(run_cli, operatorsdk_namespace, konflux_pull_secret_name):
    patch_default_sa_pull_secret(run_cli, operatorsdk_namespace, konflux_pull_secret_name)


def test_operatorsdk_run_bundle(
    run_cli,
    operatorsdk_bundle_image,
    operatorsdk_namespace,
    konflux_pull_secret_name,
    operatorsdk_install_mode,
    operatorsdk_timeout,
):
    result = run_bundle_with_sa_fixup(
        run_cli,
        operatorsdk_bundle_image,
        operatorsdk_namespace,
        konflux_pull_secret_name,
        operatorsdk_install_mode,
        operatorsdk_timeout,
    )
    assert result.returncode == 0, f"operator-sdk run bundle failed: {result.stderr}"


def test_operator_deployment_ready(run_cli, operatorsdk_namespace):
    wait_deployment_ready(run_cli, operatorsdk_namespace)
