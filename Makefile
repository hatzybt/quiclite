.PHONY: setup lint types imports test check bench bench-sim soak gui

# Thin wrappers: every target runs the same code as `python scripts/dev.py <target>`, so the
# Makefile and the Windows-friendly entry point can never drift apart.
PY ?= python

setup:
	$(PY) scripts/dev.py setup

lint:
	$(PY) scripts/dev.py lint

types:
	$(PY) scripts/dev.py types

imports:
	$(PY) scripts/dev.py imports

test:
	$(PY) scripts/dev.py test

check: lint types imports test

# Real measurements: two netem namespaces, so run it with sudo. Writes the logs under
# bench/results/ and then rebuilds every plot from those logs (gate G6).
BENCH_OUT ?= bench/results

bench:
	$(PY) scripts/dev.py bench --out $(BENCH_OUT)

# Quick check of the same pipeline without root and without netem: the simulator instead of
# the kernel. Results go to the platform temp dir so a dry run can never be mistaken for a
# real measurement. h5 is left out on purpose - 50 MB through the Python simulator takes many
# minutes per cell, which is the opposite of a quick check; H5 needs the real run anyway.
BENCH_SIM_OUT ?=
BENCH_SIM_SCENARIOS ?= h1 h2 h3 h4

bench-sim:
	$(PY) scripts/dev.py bench-sim --scenarios $(BENCH_SIM_SCENARIOS) $(if $(BENCH_SIM_OUT),--out $(BENCH_SIM_OUT),)

soak:
	$(PY) scripts/dev.py soak --seeds 1000

gui:
	$(PY) scripts/dev.py gui
