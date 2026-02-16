#!/usr/bin/env bash
set -euo pipefail

DB="data/demo.sqlite"
rm -f "$DB"

python scripts/kanban_cli.py --db "$DB" --actor demo new "Build webhook ingest endpoint" --type development --status inbox --priority 1 --repo owner/repo
python scripts/kanban_cli.py --db "$DB" --actor demo score C0001 5
python scripts/kanban_cli.py --db "$DB" --actor demo approve C0001
python scripts/kanban_cli.py --db "$DB" --actor demo start C0001
python scripts/kanban_cli.py --db "$DB" --actor demo block C0001 "Missing production webhook secret" --needed-from human
python scripts/kanban_cli.py --db "$DB" --actor demo board --limit 10

echo "\nDemo DB created at: $DB"
