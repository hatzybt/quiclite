#!/usr/bin/env bash
# Verify that tc netem works here: two netns, a veth pair, 50 ms + 1% loss both ways.
set -euo pipefail

die() {
    printf 'ERROR: %s\n' "$*" >&2
    exit 1
}

[[ "$(uname -s)" == "Linux" ]] || die "netem needs Linux; on macOS use the Docker alternative in docs/manual/04-netem.md"
[[ "${EUID}" -eq 0 ]] || die "must run as root: sudo bash tools/netem/check_netem.sh"

for cmd in ip tc ping awk; do
    command -v "${cmd}" >/dev/null 2>&1 || die "missing command '${cmd}' (install iproute2 and iputils-ping)"
done

if ip netns list | grep -Eq '^(qa|qb)([[:space:]]|$)'; then
    die "namespace qa or qb already exists; remove it first with: sudo ip netns del qa; sudo ip netns del qb"
fi

cleanup() {
    # Deleting a namespace removes its veth end, which removes the pair.
    ip netns del qa 2>/dev/null || true
    ip netns del qb 2>/dev/null || true
}
trap cleanup EXIT

ip netns add qa
ip netns add qb
ip link add veth-qa type veth peer name veth-qb
ip link set veth-qa netns qa
ip link set veth-qb netns qb
ip -n qa addr add 10.99.0.1/24 dev veth-qa
ip -n qb addr add 10.99.0.2/24 dev veth-qb
ip -n qa link set dev veth-qa up
ip -n qb link set dev veth-qb up
ip -n qa link set dev lo up
ip netns exec qa tc qdisc add dev veth-qa root netem delay 50ms loss 1%
ip netns exec qb tc qdisc add dev veth-qb root netem delay 50ms loss 1%

printf 'Pinging 10.99.0.2 from qa (5 packets; 50 ms delay on each link)...\n'
ping_output=""
if ! ping_output=$(ip netns exec qa ping -c 5 -W 2 10.99.0.2 2>&1); then
    printf '%s\n' "${ping_output}"
    die "ping failed; check NET_ADMIN capability and that the sch_netem module is available"
fi
printf '%s\n' "${ping_output}"

avg=$(printf '%s\n' "${ping_output}" | awk -F'/' '/min\/avg\/max/ {print $5; exit}')
[[ -n "${avg}" ]] || die "could not read the average RTT from the ping output above"
printf 'Average RTT: %s ms (about 100 ms is expected)\n' "${avg}"
