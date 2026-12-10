# Running commands inside the netem namespaces

The benchmark uses two Linux network namespaces:

- `qa` is the client at `10.99.0.1`.
- `qb` is the server at `10.99.0.2`.

They are joined by a veth pair. Delay and loss are applied on both ends; the
rate limit and the 100-packet queue are applied to the client's `qa` egress,
which is the bottleneck for a client-to-server bulk transfer.

## Create the pair

From the repository root, run the setup script as root:

```bash
sudo bash tools/netem/setup_ns.sh 50 1 20
```

The arguments are `RTT_MS LOSS_PERCENT RATE_MBIT`. The script prints every
`ip` and `tc` command it runs. Save that output with the benchmark result.

## Run a command in a namespace

Use `sudo ip netns exec <namespace> <command>`. For example:

```bash
sudo ip netns exec qa python -c "print('hello from qa')"
sudo ip netns exec qb python -c "print('hello from qb')"
```

## Worked example: check the link with ping

```bash
sudo ip netns exec qa ping -c 3 10.99.0.2
```

With `50` ms RTT the script puts `25ms` of delay on each end, so the round trip
is about 50 ms. With 1 % loss on each direction, one or two of the three pings
may be lost; that is expected.

## Run the benchmark

Put the server and client in different namespaces. The exact commands for the
final comparison are printed by `bench/first_run.py`; wrap them like this:

```bash
sudo ip netns exec qb <server command>
sudo ip netns exec qa <client command targeting 10.99.0.2>
```

## Remove the pair

Always clean up when finished:

```bash
sudo bash tools/netem/teardown.sh
```

The teardown script removes both namespaces; deleting a namespace also removes
its end of the veth pair.
