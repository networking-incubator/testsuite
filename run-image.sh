#!/bin/sh
# Run the testsuite-waf image against the cluster of your current kubectl
# context, without mounting your whole ~/.kube/config (it's commonly 0600,
# owned by your user only, and holds every cluster/context you have, not
# just the one you want the container to see).
#
# Instead this mints a throwaway, flattened kubeconfig containing only the
# current context (kubectl config view --minify --flatten), mounts just
# that into the container, and removes it on exit.
#
# Usage:
#   ./run-image.sh                  # run the full suite
#   ./run-image.sh -m attack -v     # extra arguments are passed to pytest
#
# Env vars (same names/defaults as the Makefile's image-build target):
#   CONTAINER_ENGINE - podman (default) or docker
#   IMAGE             - image name, default testsuite-waf
#   IMAGE_TAG         - image tag, default latest
#   REPORT_DIR        - host dir to mount for junit.xml/report.html. Unset by
#                       default: reports then stay inside the container and
#                       are discarded with it. Set it (no spaces in the path)
#                       to persist them.
set -eu

CONTAINER_ENGINE="${CONTAINER_ENGINE:-podman}"
IMAGE="${IMAGE:-testsuite-waf}"
IMAGE_TAG="${IMAGE_TAG:-latest}"

tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT

kubectl config view --minify --flatten > "$tmpdir/config"
if [ ! -s "$tmpdir/config" ] || ! grep -q "current-context" "$tmpdir/config"; then
    echo "no current kubectl context found - run 'kubectl config use-context <name>' first" >&2
    exit 1
fi
# Readable by the container's non-root user regardless of its UID; scoped to
# just the current context, so this is a much smaller exposure than the real
# kubeconfig.
chmod 644 "$tmpdir/config"

report_volume=""
if [ -n "${REPORT_DIR:-}" ]; then
    mkdir -p "$REPORT_DIR"
    # Group/other-writable so the container's fixed UID (1001, not your host
    # user) can still write junit.xml/report.html into it.
    chmod a+rwx "$REPORT_DIR"
    report_volume="-v $REPORT_DIR:/app/reports:rw,z"
fi

exec "$CONTAINER_ENGINE" run --rm \
    --network=host \
    -e KUBECONFIG=/kube/config \
    -v "$tmpdir/config:/kube/config:ro,z" \
    $report_volume \
    "$IMAGE:$IMAGE_TAG" "$@"
