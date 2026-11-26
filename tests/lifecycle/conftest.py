"""pytest options and fixtures for the operator lifecycle tests (tests/lifecycle).

Unlike tests/rules and tests/engine, which send HTTP traffic through an
already-deployed gateway, these tests manage the coraza-kubernetes-operator
Helm release itself. Options mirror the env vars of
_examples/test_getting_started_kubernetes.sh so the same values can be reused.
"""

import os

import pytest


def pytest_addoption(parser):
    parser.addoption(
        "--helm-release-name",
        default=os.environ.get("HELM_RELEASE_NAME", "coraza-kubernetes-operator"),
        help="Helm release name for the operator.",
    )
    parser.addoption(
        "--helm-chart",
        default=os.environ.get(
            "HELM_CHART", "coraza-kubernetes-operator/coraza-kubernetes-operator"
        ),
        help="Chart reference passed to `helm upgrade --install`: a repo/chart "
        "reference, or a path to a local packaged chart (e.g. "
        "./dist/coraza-kubernetes-operator-0.7.0-rc.1.tgz), in which case the "
        "Helm repo is not added and --helm-repo-url is ignored.",
    )
    parser.addoption(
        "--helm-repo-url",
        default=os.environ.get(
            "HELM_REPO_URL",
            "https://networking-incubator.github.io/coraza-kubernetes-operator/",
        ),
        help="Helm repo URL to add when --helm-chart is a repo/chart reference.",
    )
    parser.addoption(
        "--helm-namespace",
        default=os.environ.get("HELM_NAMESPACE", "coraza-system"),
        help="Namespace the operator is installed into.",
    )
    parser.addoption(
        "--helm-values-file",
        default=os.environ.get("HELM_VALUES_FILE"),
        help="Optional path to a Helm values file, passed as `-f`.",
    )


@pytest.fixture(scope="session")
def helm_release_name(request):
    return request.config.getoption("--helm-release-name")


@pytest.fixture(scope="session")
def helm_chart(request):
    return request.config.getoption("--helm-chart")


@pytest.fixture(scope="session")
def helm_repo_url(request):
    return request.config.getoption("--helm-repo-url")


@pytest.fixture(scope="session")
def helm_namespace(request):
    return request.config.getoption("--helm-namespace")


@pytest.fixture(scope="session")
def helm_values_file(request):
    return request.config.getoption("--helm-values-file")
