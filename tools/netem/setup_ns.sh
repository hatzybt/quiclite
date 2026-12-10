#!/usr/bin/env bash
# Create the qa/qb netem pair used by the TCP-vs-QUIC-lite benchmark.
# Usage: sudo bash tools/netem/setup_ns.sh RTT_MS LOSS_PERCENT RATE_MBIT
# The client is qa (10.99.0.1) and the server is qb (10.99.0.2). The bottleneck
# rate and the 100-packet queue are applied to qa's egress, where the client
# sends its bulk traffic.
set -euo pipefail

die() {
    printf 'ERROR: %s\n' "$*" >&2
    exit 1
}

run() {
    printf '+ %s\n' "$*"
    "$@"
}

usage() {
    printf 'Usage: sudo bash tools/netem/setup_ns.sh RTT_MS LOSS_PERCENT RATE_MBIT\n' >&2
    printf 'Example: sudo bash tools/netem/setup_ns.sh 50 1 20\n' >&2
    exit 2
}

[[ $# -eq 3 ]] || usage
RTT_MS=$1
LOSS_PERCENT=$2
RATE_MBIT=$3

[[ "$(uname -s)" == "Linux" ]] || die "netem needs Linux; use the Docker alternative in docs/manual/04-netem.md"
[[ "${EUID}" -eq 0 ]] || die "must run as root: sudo bash tools/netem/setup_ns.sh RTT_MS LOSS_PERCENT RATE_MBIT"

[[ "${RTT_MS}" =~ ^[0-9]+([.][0-9]+)?$ ]] || die "RTT_MS must be a number, got '${RTT_MS}'"
[[ "${LOSS_PERCENT}" =~ ^[0-9]+([.][0-9]+)?$ ]] || die "LOSS_PERCENT must be a number, got '${LOSS_PERCENT}'"
[[ "${RATE_MBIT}" =~ ^[0-9]+([.][0-9]+)?$ ]] || die "RATE_MBIT must be a number, got '${RATE_MBIT}'"

for cmd in ip tc awk; do
    command -v "${cmd}" >/dev/null 2>&1 || die "missing command '${cmd}' (install iproute2)"
done

if ip netns list | grep -Eq '^(qa|qb)([[:space:]]|$)'; then
    die "namespace qa or qb already exists; run: sudo bash tools/netem/teardown.sh"
fi

cleanup_on_error() {
    status=$?
    if [[ "${status}" -ne 0 ]]; then
        printf 'setup failed; removing qa and qb\n' >&2
        ip netns del qa 2>/dev/null || true
        ip netns del qb 2>/dev/null || true
    fi
}
trap cleanup_on_error EXIT

HALF_DELAY_MS=$(awk -v rtt="${RTT_MS}" 'BEGIN { printf "%.3f", rtt / 2 }')

run ip netns add qa
run ip netns add qb
run ip link add veth-qa type veth peer name veth-qb
run ip link set veth-qa netns qa
run ip link set veth-qb netns qb
run ip -n qa addr add 10.99.0.1/24 dev veth-qa
run ip -n qb addr add 10.99.0.2/24 dev veth-qb
run ip -n qa link set dev veth-qa up
run ip -n qb link set dev veth-qb up
run ip -n qa link set dev lo up
run ip -n qb link set dev lo up

# Delay and loss in both directions (RTT/2 per link), so the round trip is RTT_MS.
run ip netns exec qa tc qdisc add dev veth-qa root netem \
    delay "${HALF_DELAY_MS}ms" loss "${LOSS_PERCENT}%" rate "${RATE_MBIT}mbit" limit 100
run ip netns exec qb tc qdisc add dev veth-qb root netem \
    delay "${HALF_DELAY_MS}ms" loss "${LOSS_PERCENT}%"

printf '\nqa = client 10.99.0.1, qb = server 10.99.0.2\n'
printf 'delay %sms on each link, loss %s%% each way, rate %smbit on qa egress\n' \
    "${HALF_DELAY_MS}" "${LOSS_PERCENT}" "${RATE_MBIT}"
printf 'Remove everything with: sudo bash tools/netem/teardown.sh\n'
