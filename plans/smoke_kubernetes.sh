
function err() {
    echo "[ERROR] $@" >&2
    exit 1
}

if [[ -z ${HELM_CHART} ]]; then
    err "HELM_CHART not supplied"
fi


VERSION="$(echo ${HELM_CHART} | sed -E 's#.*-([0-9]+\.[0-9]+\.[0-9]+(-[a-zA-Z0-9.]+)?)\.tgz$#\1#')"
PLAN_NAME="$0"
TEST_RUN_NAME="${PLAN_NAME}-${VERSION}"

echo "Running  === ${TEST_RUN_NAME} ==="

pytest -v \
    --log-cli-level info \
    --log-file-level info \
    --self-contained-html \
    --html reports/${TEST_RUN_NAME}.html \
    --junitxml reports/junit-${TEST_RUN_NAME}.xml \
    \
    lifecycle/helm/test_helm_install_kubernetes.py \
    info \
    \
    scenarios/getting_started/kubernetes \
    \
    lifecycle/helm/test_helm_uninstall.py