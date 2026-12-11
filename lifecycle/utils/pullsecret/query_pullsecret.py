"""Log which registries are currently configured in the cluster's global
pull secret (openshift-config/pull-secret).

Utility test, not a correctness check: confirms (e.g. in CI logs, or
interactively with `--log-cli-level=info`) that a registry's credentials are
present before/after install_pullsecret.py / uninstall_pullsecret.py, or
helps debug a pull failure. Logs only registry hostnames ("auths" keys),
never auth/token values.
"""

import logging

from _lifecycle import get_dockerconfigjson


logger = logging.getLogger(__name__)


def test_pullsecret_query(run_cli, pullsecret_name, pullsecret_namespace, pullsecret_registry):
    config = get_dockerconfigjson(run_cli, pullsecret_name, pullsecret_namespace)
    registries = sorted(config.get("auths", {}))
    logger.info(
        "registries configured in %s/%s: %s", pullsecret_namespace, pullsecret_name, registries
    )
    if pullsecret_registry in registries:
        logger.info("%s is present", pullsecret_registry)
    else:
        logger.info("%s is NOT present", pullsecret_registry)
