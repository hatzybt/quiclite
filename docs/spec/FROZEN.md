# Contracts frozen (end of week 1)

- Date: 2026-11-26
- Commit: `f030d4be96a792990baade3177156ec6e8d7f89d`
- Tag: `contracts-v1`

Signatures are frozen. A change needs an ADR (python scripts/agentkit.py adr) and a message to every caller.

The frozen signatures are the contract-lock table in [02-contracts.md](02-contracts.md).
The test `tests/unit/test_contracts_frozen.py` checks them with `inspect.signature`.
