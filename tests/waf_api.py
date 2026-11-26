"""Shared constants for the coraza-kubernetes-operator's CRDs and well-known
labels, used across tests/crd, tests/reproducers, and tests/sut_info.

A plain importable module, not a conftest.py: pytest treats conftest.py
specially (per-directory fixture/option registration), and with no
__init__.py anywhere under tests/, two conftest.py files registering the same
option name collide at the session level (see tests/getting_started's
--tutorial-namespace history). A plain module has none of that -
`pythonpath = ["tests"]` in pyproject.toml makes this importable from
anywhere as `from waf_api import ...`, regardless of directory depth.
"""

API_GROUP = "waf.k8s.coraza.io"
API_VERSION = "v1alpha1"

ENGINE_PLURAL = "engines"
ENGINE_API_VERSION = f"{API_GROUP}/{API_VERSION}"

# Added to every Engine by EngineReconciler on its first reconcile; only its
# own reconcile loop ever clears it (see tests/reproducers/engine).
ENGINE_NETWORK_POLICY_FINALIZER = f"{API_GROUP}/network-policy-cleanup"

# Label on the operator's own Deployment/Pod. Independent of the Helm
# release name, which varies (see tests/sut_info, tests/reproducers/engine).
OPERATOR_LABEL_SELECTOR = "control-plane=coraza-controller-manager"
