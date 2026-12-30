# AGENTS.md — Yuma AttackLab

Built by AKAS — Aksara Labs (https://aksaralabs.xyz). MIT licensed.

## What this is
A Python standard-library-only simulator for stress-testing Bittensor-style Yuma Consensus incentives against adversarial validators and miners, with JSON and static HTML/SVG reports.

## Working here
- Read README.md first; it is the source of truth for how to run this.
- Run/verify: Run the unit tests with `python -m unittest discover -s tests -v`. See README for scenario sweeps.
- Keep changes small and honest: no invented features, demos, or metrics.
- Never commit secrets: no API keys, tokens, passwords, or private keys.
  Configuration belongs in environment variables or a local, git-ignored
  `.env` (see `.env.example` where present).
- Update CHANGELOG.md (Unreleased) and FAQ.md when behaviour or setup changes.
- CI must be green before merging.
