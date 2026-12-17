## What this does

Merges registry credentials into the cluster's global pull secret
(`openshift-config/pull-secret`), so kubelet can pull images from a registry
the cluster wasn't originally provisioned with credentials for - by default
`registry.stage.redhat.io`, for pre-GA images that aren't yet on
`registry.redhat.io`. Independent of any operator install method, and often
paired with [../idms](../idms) (e.g. an IDMS redirects
`registry.redhat.io/...` refs to `registry.stage.redhat.io`, and this
supplies the credentials to actually pull them).

Always a **merge**, never a replace: `openshift-config/pull-secret` already
carries whatever credentials the cluster installer provisioned it with, and
`install_pullsecret.py`/`uninstall_pullsecret.py` only ever add or remove the
specific registry keys from `WAF_PULL_SECRET_FILE` - everything else already
in the secret is left untouched.

## Getting a pull secret file

`${XDG_RUNTIME_DIR}/containers/auth.json` accumulates credentials for every
registry you've ever `podman login`-ed into, not just the ones needed here -
filter it down to just the registries actually needed, rather than handing
`WAF_PULL_SECRET_FILE` (and from there, `install_pullsecret.py`) everything
else in it too. Needed, by default: `registry.stage.redhat.io`,
`image-rbac-proxy.apps.kflux-prd-rh02.0fk9.p1.openshiftapps.com`, and
`quay.io/waf`. `registry.redhat.io` is deliberately left out unless you
specifically need it too - uncomment it below if so:

```bash
podman login -u unused registry.stage.redhat.io
# paste the token when prompted
podman login -u unused image-rbac-proxy.apps.kflux-prd-rh02.0fk9.p1.openshiftapps.com
# paste the token when prompted
podman login -u unused quay.io/waf
# paste the token when prompted
```

```bash

REGISTRIES=(
  registry.stage.redhat.io
  image-rbac-proxy.apps.kflux-prd-rh02.0fk9.p1.openshiftapps.com
  quay.io/waf
  # registry.redhat.io
)

# only keeps whichever of REGISTRIES actually have an entry in auth.json -
# logging into just some of them (or none yet) isn't an error here
jq --argjson registries "$(printf '%s\n' "${REGISTRIES[@]}" | jq -R . | jq -s .)" \
  '{auths: (.auths | with_entries(select(.key as $k | $registries | index($k))))}' \
  "${XDG_RUNTIME_DIR}/containers/auth.json" > pull-secret.json

jq -r '.auths | keys[]' pull-secret.json   # confirm which of them actually made it in
```

## Running

```bash
# merge pull-secret.json's credentials into openshift-config/pull-secret,
# and wait for the resulting node rollout to finish
WAF_PULL_SECRET_FILE=/path/to/pull-secret.json \
pytest lifecycle/utils/pullsecret/install_pullsecret.py

# confirm what's configured (logs registry hostnames only, never credentials)
pytest lifecycle/utils/pullsecret/query_pullsecret.py

# ... install/run whatever needed the new registry's images ...

# remove exactly the keys pull-secret.json added, leaving everything else
# in openshift-config/pull-secret as-is
WAF_PULL_SECRET_FILE=/path/to/pull-secret.json \
pytest lifecycle/utils/pullsecret/uninstall_pullsecret.py
```

## Configuration

Environment variables only (no CLI options - see `conftest.py` for why).
`WAF_PULL_SECRET_FILE` is the same var `../konflux/operatorsdk` and
`../konflux/catalog` use for the same kind of credentials file, applied here
to the cluster-wide pull secret instead of a per-namespace `Secret`.

| Env var | Default | Meaning |
|---|---|---|
| `WAF_PULL_SECRET_FILE` | *(required)* | Path to a `.dockerconfigjson` file (e.g. from `podman login`) whose `auths` entries get merged in/removed |
| `PULLSECRET_REGISTRY` | `registry.stage.redhat.io` | Documentation/logging default only - `query_pullsecret.py` reports whether this registry is present; the merge/remove steps act on every key in `WAF_PULL_SECRET_FILE`, not just this one |
| `PULLSECRET_NAME` | `pull-secret` | Name of the global pull secret |
| `PULLSECRET_NAMESPACE` | `openshift-config` | Namespace of the global pull secret |

## Gotcha: OpenShift only - every test here skips on kind (or any non-OpenShift cluster)

`openshift-config/pull-secret` and the Machine Config Operator that
propagates it only exist on OpenShift. `require_openshift` in `conftest.py`
detects this (`tests/k8s_helpers.py`'s `is_openshift`) and skips every test
here on anything else, instead of failing confusingly on a missing CRD.

On kind, reach for one of these instead, depending on what you actually
need:
- **The image is already built/available locally**: `kind load docker-image`
  or `kind load image-archive` preloads it straight into the node's
  containerd, bypassing pull secrets (and the registry) entirely.
- **The image must be pulled from a registry**: a per-namespace `Secret` +
  a patch on that namespace's `default` ServiceAccount, the same pattern
  `lifecycle/konflux/operatorsdk/_lifecycle.py`'s `create_pull_secret`/
  `patch_default_sa_pull_secret` already implements - kind has no
  equivalent of a single cluster-wide secret every node consults.

## Gotcha: this is a cluster-wide action

`openshift-config/pull-secret` is a cluster singleton - merging or removing
credentials here affects every node and namespace, not just whatever you're
about to install. The Machine Config Operator syncs the change to every
node's `/var/lib/kubelet/config.json` (no reboot, unlike [../idms](../idms),
but `test_machineconfigpools_updated` still waits for the rollout).
