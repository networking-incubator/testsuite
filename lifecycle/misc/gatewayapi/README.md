## What this does

Enables Gateway API on OpenShift the official, documented way: applying a
`GatewayClass` named `openshift-default`. `openshift-ingress-operator`
detects it and provisions the Istio-based implementation behind it
automatically - no Subscription, channel, or catalog source to pick.

See https://docs.redhat.com/en/documentation/openshift_container_platform/5.0/html/ingress_and_load_balancing/configuring-gateway-api

This is one of two ways this suite can satisfy the waf operator's
`envoyfilters.networking.istio.io` CRD prerequisite (see
../../../csv-required-istio-api.md) - the other being
[../servicemesh](../servicemesh), which subscribes to `servicemeshoperator3`
directly. Both are kept: either leaves the cluster in a state the waf
operator can start up in, and this one is the path OpenShift documents as
supported.

## Config

Env var only (no CLI options) - a dedicated prerequisite step, not something
iterated on ad hoc.

| env var                        | default                               |
| ------------------------------ | -------------------------------------- |
| `GATEWAYCLASS_NAME`             | `openshift-default`                    |
| `GATEWAYCLASS_CONTROLLER_NAME`  | `openshift.io/gateway-controller/v1`   |

## Running

```bash
# create the GatewayClass and wait for it to become Accepted, then wait for
# openshift-ingress-operator to provision the EnvoyFilter CRD behind it
pytest lifecycle/misc/gatewayapi/test_gatewayapi_install.py

# ... install and run the waf operator ...

# remove the GatewayClass (leaves whatever openshift-ingress-operator
# provisioned behind it - see test_gatewayapi_uninstall.py)
pytest lifecycle/misc/gatewayapi/test_gatewayapi_uninstall.py
```

## Gotcha: this is a cluster-wide action

`openshift-ingress-operator` is a cluster singleton, and provisioning Gateway
API support behind `openshift-default` affects every namespace, not just the
one a particular test run cares about. If something else on the cluster
already manages Gateway API support, check before running this.

## Uninstall: usually unnecessary, and never removes the EnvoyFilter CRD

Deleting the GatewayClass doesn't undo what `openshift-ingress-operator`
provisioned behind it - the EnvoyFilter CRD and any Istio control plane
resources stay, the same way `../servicemesh`'s uninstall leaves CRDs behind.
Usually there's no need to run the uninstall test at all between runs.
