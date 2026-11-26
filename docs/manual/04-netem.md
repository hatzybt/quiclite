# 04 - Check that netem works on this machine

We use Python's seeded proxy and simulator for protocol tests (any OS). For the
final TCP comparison we need real loss, so we use Linux `tc netem`. Check this
once in week 1: only E and one reviewer need netem; everyone else can use the
proxy and simulator.

## Human steps (do these yourself, not the AI)

1. Open a terminal on a Linux machine (or use the Docker alternative below).
2. From the repository root run:

   ```
   sudo bash tools/netem/check_netem.sh
   ```

3. You will be asked for your password; that is normal. The script needs root
   to create network namespaces and `tc qdisc` rules.
4. Copy the **whole** output (including the last "Average RTT" line) and paste
   it into `progress/journal/E-W1-05.md` under the heading `Human ran`.
5. Add one row to the table below with your laptop, OS and whether it worked.

The script cleans up after itself even on failure: both namespaces (`qa`,
`qb`) and the veth pair are deleted by a `trap` when it exits. If it says
"namespace qa or qb already exists", remove them first with
`sudo ip netns del qa; sudo ip netns del qb`.

## Expected output

It prints a normal `ping -c 5` summary, for example:

```
Pinging 10.99.0.2 from qa (5 packets; 50 ms delay on each link)...
PING 10.99.0.2 (10.99.0.2) 56(84) bytes of data.
64 bytes from 10.99.0.2: icmp_seq=1 ttl=64 time=100.4 ms
...
--- 10.99.0.2 ping statistics ---
5 packets transmitted, 5 received, 0% packet loss, time 4004ms
rtt min/avg/max/mdev = 100.123/100.456/100.789/0.234 ms
Average RTT: 100.456 ms (about 100 ms is expected)
```

The RTT is about **100 ms**, not 50 ms, because the packet is delayed 50 ms on
the way out and 50 ms on the way back. With 1 % loss on each link, 0, 1 or 2 of
the 5 packets may be lost; that is fine as long as the average RTT is near
100 ms. A result near 0 ms means netem was not installed on both ends.

If it fails on a laptop (no `NET_ADMIN`, missing `sch_netem`, no root), record
"no" in the table and use the shared Linux box or Docker instead.

## Docker alternative

If you cannot use namespaces on the host, run a container with `NET_ADMIN`:

```
docker run --rm -it --cap-add NET_ADMIN \
  -v "$PWD":/work -w /work ubuntu:22.04 bash
```

Then inside the container:

```
apt-get update && apt-get install -y iproute2 iputils-ping
bash tools/netem/check_netem.sh
```

`--cap-add NET_ADMIN` is required; a plain container cannot create namespaces
or qdiscs. If `tc qdisc add ... netem` fails, load the module on the host with
`sudo modprobe sch_netem` and try again.

## Results table (fill in by hand)

| Laptop | OS | Works? (yes/no) | Notes |
| --- | --- | --- | --- |
|  |  |  |  |
|  |  |  |  |
|  |  |  |  |

## Human ran

_Paste the exact script output here after running it as root._
