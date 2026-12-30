# Development — yuma-attacklab

Stress-test Bittensor Yuma Consensus incentive mechanisms against collusion, Sybil swarms, weight-copying and stake whales — find the breakpoint before mainnet.

## Repository layout

Top-level entries in this repository:

- `.github`
- `.gitignore`
- `AGENTS.md`
- `CHANGELOG.md`
- `FAQ.md`
- `LICENSE`
- `README.md`
- `dashboard.html`
- `epochs.json`
- `pitch`
- `report.html`
- `results.json`
- `tests`
- `yuma_attacklab`

## Stack

- Python sources present
- Static HTML entry point present

## Checks

CI runs the following commands (taken from the workflow files in this repo):

```bash
python -m unittest discover -s tests -v
```

Run the same checks locally before pushing. A pull request should only be merged when CI is green.

## Documentation

- [README](../README.md)
- [FAQ](../FAQ.md)
- [Agent guide](../AGENTS.md)
- [Changelog](../CHANGELOG.md)

Architecture notes have not been split into a separate document yet; the layout above is the current source of truth.

## Safety

- Never commit secrets, tokens, private keys, or `.env` files.
- Keep changes small and describe how they were verified in the pull request.
