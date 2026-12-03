#!/bin/sh
# Run the test suite's pytest invocation against a Kubernetes/OpenShift cluster.
#
# KUBECONFIG - path to a mounted kubeconfig file granting cluster access.
#              Not required when running in-cluster: a mounted
#              ServiceAccount token is used instead.
# HEADERS    - extra pytest arguments, word-split by the shell,
#              e.g. "--header 'Host: waf.example.com'"
# REPORT_DIR - where junit.xml and report.html are written, /app/reports by
#              default. Set it to an empty value to skip report generation.
#
# Any arguments given to the container are appended to the pytest command.
set -eu

in_cluster_token=/var/run/secrets/kubernetes.io/serviceaccount/token
if { [ -n "${KUBECONFIG:-}" ] && [ -r "$KUBECONFIG" ]; } || [ -r "$in_cluster_token" ]; then
    :
else
    echo "Mount kube config to /app/kubeconfig" >&2
    echo "${KUBECONFIG}"
    echo "$(ls -ls ${KUBECONFIG})"
    exit 2
fi

if [ -n "${HEADERS:-}" ]; then
    eval "set -- $HEADERS \"\$@\""
fi

case " $* " in
    *" --log-cli-level"*) ;;
    *) set -- --log-cli-level=info "$@" ;;
esac
case " $* " in
    *" --log-file-level"*) ;;
    *) set -- --log-file-level=info "$@" ;;
esac

report_dir="${REPORT_DIR-/app/reports}"
if [ -n "$report_dir" ]; then
    if ! mkdir -p "$report_dir" 2>/dev/null || [ ! -w "$report_dir" ]; then
        echo "Report directory $report_dir is not writable, skipping reports." >&2
        report_dir=""
    fi
fi

if [ -n "$report_dir" ]; then
    case " $* " in
        *" --junitxml"*) ;;
        *) set -- "--junitxml=$report_dir/junit.xml" "$@" ;;
    esac
    case " $* " in
        *" --html"*) ;;
        *) set -- "--html=$report_dir/report.html" --self-contained-html "$@" ;;
    esac
fi

exec pytest "$@"
