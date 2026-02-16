# agentic-kanban

Agentic kanban workflow kit for idea -> approval -> execution loops.

## What this repo gives you

- Opinionated way-of-working (`docs/WAY-OF-WORKING.md`)
- SQLite schema for cards/events/tasks/blocks (`schema/schema.sql`)
- Lightweight CLI (`scripts/kanban_cli.py`)
- Demo script to replay a full flow (`scripts/demo_flow.sh`)

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
python scripts/kanban_cli.py --db data/ops.sqlite new "My first card" --type development --status inbox
python scripts/kanban_cli.py --db data/ops.sqlite approve C0001
python scripts/kanban_cli.py --db data/ops.sqlite start C0001
python scripts/kanban_cli.py --db data/ops.sqlite block C0001 "Need API key" --needed-from human
python scripts/kanban_cli.py --db data/ops.sqlite board
```

Or run the canned demo:

```bash
bash scripts/demo_flow.sh
```

## Workflow model

States:

`inbox -> qualify -> ready -> doing -> review -> shipped`

Cross-cutting state:

`blocked`

## Notes

- This is the public, generic version of our internal process.
- Keep secrets/tokens out of this repo.
