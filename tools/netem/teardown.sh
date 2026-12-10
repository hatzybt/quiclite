#!/usr/bin/env bash
# Remove the qa/qb netem pair created by tools/netem/setup_ns.sh.
set -euo pipefail

die() {
    printf 'ERROR: %s\n' "$*" >&2
    exit 1
}

[[ "$(uname -s)" == "Linux" ]] || die "netem needs Linux; use the Docker alternative in docs/manual/04-netem.md"
[[ "${EUID}" -eq 0 ]] || die "must run as root: sudo bash tools/netem/teardown.sh"

for ns in qa qb; do
    if ip netns list | grep -Eq "^${ns}([[:space:]]|$)"; then
        printf '+ ip netns del %s\n' "${ns}"
        ip netns del "${ns}"
    else
        printf 'namespace %s is already absent\n' "${ns}"
    fi
done

printf 'Removed qa/qb namespaces (the veth pair goes with them).\n'
