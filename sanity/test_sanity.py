"""Preflight checks for everything the real suite (tests/, lifecycle/) needs
before it's worth running: required CLI tools, the Python environment, a
reachable Kubernetes cluster, and that tests/ actually collects.

Not part of tests/ (see conftest.py), so a bare `pytest`/`make test` never
runs this - only an explicit `pytest sanity` does.
"""

import importlib
import shutil
import sys

import pytest


# kubectl: used directly by info and lifecycle/helm.
# helm: used by lifecycle/helm to install/uninstall the operator.
REQUIRED_BINARIES = ("kubectl", "helm")

# oc: scenarios/getting_started/openshift and lifecycle/konflux/catalog
# (internal-registry login). opm: lifecycle/konflux/catalog (FBC rendering).
# skopeo: lifecycle/konflux/catalog (pushing the catalog image through a
# port-forward, where docker/podman push can't skip TLS verification).
# Not every environment targets OpenShift or runs that lifecycle variant, so
# their absence is reported, not failed.
OPTIONAL_BINARIES = ("oc", "opm", "skopeo")

REQUIRED_PYTHON_PACKAGES = ("pytest", "pytest_html", "requests", "kubernetes")


@pytest.mark.parametrize("binary", REQUIRED_BINARIES)
def test_required_binary_available(binary):
    assert shutil.which(binary), f"{binary} not found on PATH"


def test_optional_binaries_reported():
    for binary in OPTIONAL_BINARIES:
        path = shutil.which(binary)
        status = f"found at {path}" if path else "not found (some lifecycle variants only)"
        print(f"{binary}: {status}")


@pytest.mark.parametrize("package", REQUIRED_PYTHON_PACKAGES)
def test_required_python_package_importable(package):
    importlib.import_module(package)


def test_kube_cluster_reachable(run_cli):
    result = run_cli("kubectl", "version", "--request-timeout=5s")
    assert result.returncode == 0, (
        "kubectl cannot reach a cluster - set KUBECONFIG to a readable "
        "kubeconfig, or run in-cluster with a mounted ServiceAccount token: "
        f"{result.stderr}"
    )


def test_suite_collects_cleanly(run_cli):
    result = run_cli(sys.executable, "-m", "pytest", "--collect-only", "-q")
    assert result.returncode == 0, f"tests/ failed to collect:\n{result.stdout}\n{result.stderr}"
