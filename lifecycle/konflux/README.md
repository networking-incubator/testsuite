## What this is

Installs the coraza-kubernetes-operator from pre-GA, Konflux-built images -
either through a real FBC catalog ([catalog](catalog)) or a bare
`operator-sdk run bundle` ([operatorsdk](operatorsdk)) - to test builds that
aren't on `registry.redhat.io` yet. See each subdirectory's own README for
usage.

## Highly experimental - probably broken

This variant exists to unblock early testing against Konflux builds, not as
a maintained install path. Expect rough edges, especially in
[operatorsdk](operatorsdk).

### Known issue: `operator-sdk run bundle` can leak a background process

`operatorsdk/_lifecycle.py`'s `run_bundle_with_sa_fixup` starts
`operator-sdk run bundle` in the background (`subprocess.Popen`) and polls
for the operator's ServiceAccount/Deployment to patch a Konflux pull secret
onto. If that poll times out, or a later `kubectl patch`/restart call fails,
the exception propagates without the code ever reaching `proc.communicate()`
- the `operator-sdk run bundle` process is never terminated or reaped.

In practice: a failed `install_operatorsdk.py` run can leave an
`operator-sdk run bundle` process running in the background indefinitely
(its stdout/stderr pipes can eventually fill and block it). If a run fails
partway through, check for and kill any leftover process (e.g.
`pkill -f 'operator-sdk run bundle'`) before retrying.
