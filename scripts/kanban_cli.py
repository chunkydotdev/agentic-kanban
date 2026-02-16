#!/usr/bin/env python3
import argparse
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

IDEA_CONFIG_PATH = Path("kanban/idea-generation.config.json")

VALID_STATUSES = ["inbox", "qualify", "ready", "doing", "review", "shipped", "blocked"]
VALID_TYPES = ["development", "ops", "bug", "chore", "idea"]


def now_iso():
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


def connect(db_path: str):
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    return con


def ensure_schema(con: sqlite3.Connection):
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS cards (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          external_id TEXT UNIQUE,
          title TEXT NOT NULL,
          type TEXT NOT NULL CHECK (type IN ('idea','development','ops','bug','chore')),
          repo TEXT,
          status TEXT NOT NULL CHECK (status IN ('inbox','qualify','ready','doing','review','shipped','blocked')),
          priority INTEGER NOT NULL DEFAULT 2,
          owner TEXT,
          due_at TEXT,
          committed INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL DEFAULT (datetime('now')),
          updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS card_events (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          card_id INTEGER NOT NULL,
          ts TEXT NOT NULL DEFAULT (datetime('now')),
          actor TEXT NOT NULL,
          event TEXT NOT NULL,
          data_json TEXT,
          FOREIGN KEY(card_id) REFERENCES cards(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS card_blocks (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          card_id INTEGER NOT NULL,
          reason TEXT NOT NULL,
          needed_from TEXT,
          opened_at TEXT NOT NULL DEFAULT (datetime('now')),
          cleared_at TEXT,
          FOREIGN KEY(card_id) REFERENCES cards(id) ON DELETE CASCADE
        );
        """
    )
    cols = [r[1] for r in con.execute("PRAGMA table_info(cards)").fetchall()]
    if "committed" not in cols:
        con.execute("ALTER TABLE cards ADD COLUMN committed INTEGER NOT NULL DEFAULT 0")
        con.execute("UPDATE cards SET committed = CASE WHEN type='development' THEN 1 ELSE 0 END")
    if "goal_fit_score" not in cols:
        con.execute("ALTER TABLE cards ADD COLUMN goal_fit_score INTEGER")
    if "archived_at" not in cols:
        con.execute("ALTER TABLE cards ADD COLUMN archived_at TEXT")
    if "archive_reason" not in cols:
        con.execute("ALTER TABLE cards ADD COLUMN archive_reason TEXT")
    con.commit()


def card_ref(card_id: int) -> str:
    return f"C{card_id:04d}"


def find_card(con: sqlite3.Connection, ref: str):
    ref = ref.strip()
    if ref.upper().startswith("C") and ref[1:].isdigit():
        cid = int(ref[1:])
    elif ref.isdigit():
        cid = int(ref)
    else:
        return None
    return con.execute("SELECT * FROM cards WHERE id = ?", (cid,)).fetchone()


def log_event(con, card_id: int, actor: str, event: str, data=None):
    payload = json.dumps(data or {})
    con.execute(
        "INSERT INTO card_events(card_id, actor, event, data_json) VALUES (?,?,?,?)",
        (card_id, actor, event, payload),
    )


def set_status(con, card_id: int, status: str):
    con.execute(
        "UPDATE cards SET status = ?, updated_at = datetime('now') WHERE id = ?",
        (status, card_id),
    )


def set_committed(con, card_id: int, committed: int):
    con.execute(
        "UPDATE cards SET committed = ?, updated_at = datetime('now') WHERE id = ?",
        (1 if committed else 0, card_id),
    )


def set_goal_fit(con, card_id: int, score: int):
    con.execute(
        "UPDATE cards SET goal_fit_score = ?, updated_at = datetime('now') WHERE id = ?",
        (score, card_id),
    )


def archive_card(con, card_id: int, reason: str, actor: str):
    con.execute(
        "UPDATE cards SET status = 'shipped', archived_at = datetime('now'), archive_reason = ?, updated_at = datetime('now') WHERE id = ?",
        (reason, card_id),
    )
    log_event(con, card_id, actor, "auto_archived", {"reason": reason})


def cmd_new(con, args):
    if args.type not in VALID_TYPES:
        print(f"ERR invalid type: {args.type}")
        return 1
    cur = con.execute(
        """
        INSERT INTO cards(title, type, repo, status, priority, owner, due_at, committed)
        VALUES (?,?,?,?,?,?,?,?)
        """,
        (args.title, args.type, args.repo, args.status, args.priority, args.owner, args.due_at, args.committed),
    )
    card_id = cur.lastrowid
    con.execute("UPDATE cards SET external_id = ? WHERE id = ?", (card_ref(card_id), card_id))
    log_event(con, card_id, args.actor, "created", {"title": args.title, "type": args.type, "committed": int(args.committed)})
    con.commit()
    print(f"OK {card_ref(card_id)} created in {args.status} committed={int(args.committed)}")
    return 0


def transition(con, card, to_status, actor, event_name, extra=None):
    current = card["status"]
    allowed = {
        "inbox": {"qualify", "blocked"},
        "qualify": {"ready", "blocked"},
        "ready": {"doing", "blocked"},
        "doing": {"review", "blocked", "ready"},
        "review": {"shipped", "doing", "blocked"},
        "blocked": {"ready", "doing", "qualify"},
        "shipped": set(),
    }
    if to_status not in allowed.get(current, set()):
        print(f"ERR invalid transition: {current} -> {to_status}")
        return 1
    if current == "qualify" and to_status == "ready":
        score = card["goal_fit_score"]
        if score is None:
            print("ERR goal_fit_score required before qualify -> ready")
            return 1
        if int(score) < 3:
            archive_card(con, card["id"], f"goal_fit_score={score} < 3", actor)
            con.commit()
            print(f"OK {card_ref(card['id'])} auto-archived (goal_fit_score={score})")
            return 0
    set_status(con, card["id"], to_status)
    log_event(con, card["id"], actor, event_name, extra or {"from": current, "to": to_status})
    con.commit()
    print(f"OK {card_ref(card['id'])} {current} -> {to_status}")
    return 0


def cmd_approve(con, args):
    card = find_card(con, args.ref)
    if not card:
        print("ERR unknown card")
        return 1
    set_committed(con, card["id"], 1)
    log_event(con, card["id"], args.actor, "committed", {"committed": 1})
    con.commit()
    card = find_card(con, args.ref)
    current = card["status"]
    if current == "inbox":
        rc = transition(con, card, "qualify", args.actor, "approved")
        if rc != 0:
            return rc
        card = find_card(con, args.ref)
        return transition(con, card, "ready", args.actor, "auto_readied")
    if current == "qualify":
        return transition(con, card, "ready", args.actor, "approved")
    if current in {"ready", "doing", "review", "blocked", "shipped"}:
        print(f"OK {card_ref(card['id'])} committed=1")
        return 0
    print(f"ERR cannot approve from {current}")
    return 1


def cmd_start(con, args):
    card = find_card(con, args.ref)
    if not card:
        print("ERR unknown card")
        return 1
    if int(card["committed"] or 0) == 0:
        set_committed(con, card["id"], 1)
        log_event(con, card["id"], args.actor, "committed", {"committed": 1, "reason": "start"})
        con.commit()
        card = find_card(con, args.ref)
    if card["status"] == "inbox":
        # auto-qualify shortcut
        rc = transition(con, card, "qualify", args.actor, "auto_qualified")
        if rc != 0:
            return rc
        card = find_card(con, args.ref)
    if card["status"] == "qualify":
        rc = transition(con, card, "ready", args.actor, "auto_readied")
        if rc != 0:
            return rc
        card = find_card(con, args.ref)
    return transition(con, card, "doing", args.actor, "started")


def cmd_block(con, args):
    card = find_card(con, args.ref)
    if not card:
        print("ERR unknown card")
        return 1
    reason = " ".join(args.reason).strip()
    if not reason:
        print("ERR missing reason")
        return 1
    if card["status"] != "blocked":
        rc = transition(con, card, "blocked", args.actor, "blocked", {"reason": reason})
        if rc != 0:
            return rc
    con.execute(
        "INSERT INTO card_blocks(card_id, reason, needed_from) VALUES (?,?,?)",
        (card["id"], reason, args.needed_from),
    )
    con.commit()
    print(f"OK {card_ref(card['id'])} blocked: {reason}")
    return 0


def cmd_done(con, args):
    card = find_card(con, args.ref)
    if not card:
        print("ERR unknown card")
        return 1
    if card["status"] == "doing":
        rc = transition(con, card, "review", args.actor, "moved_to_review")
        if rc != 0:
            return rc
        card = find_card(con, args.ref)
    return transition(con, card, "shipped", args.actor, "done")


def cmd_show(con, args):
    card = find_card(con, args.ref)
    if not card:
        print("ERR unknown card")
        return 1
    events = con.execute(
        "SELECT ts, actor, event, data_json FROM card_events WHERE card_id = ? ORDER BY id DESC LIMIT 3",
        (card["id"],),
    ).fetchall()
    block = con.execute(
        "SELECT reason, needed_from, opened_at FROM card_blocks WHERE card_id = ? AND cleared_at IS NULL ORDER BY id DESC LIMIT 1",
        (card["id"],),
    ).fetchone()
    print(f"{card_ref(card['id'])} {card['title']}")
    print(f"type={card['type']} committed={int(card['committed'] or 0)} status={card['status']} priority=P{card['priority']} goal_fit={card['goal_fit_score'] if card['goal_fit_score'] is not None else '-'} owner={card['owner'] or '-'}")
    if block:
        print(f"blocker={block['reason']} needed_from={block['needed_from'] or '-'}")
    if events:
        print("events:")
        for e in events:
            print(f"- {e['ts']} {e['actor']} {e['event']}")
    return 0


def cmd_board(con, args):
    rows = con.execute(
        "SELECT id, title, status, priority, committed FROM cards WHERE status != 'shipped' ORDER BY priority ASC, id ASC"
    ).fetchall()
    buckets = {k: [] for k in ["ready", "doing", "blocked", "review", "inbox", "qualify"]}
    for r in rows:
        buckets.setdefault(r["status"], []).append(r)
    for key in ["ready", "doing", "blocked", "review", "inbox", "qualify"]:
        items = buckets.get(key, [])
        print(f"{key.upper()} ({len(items)})")
        for r in items[: args.limit]:
            flag = "C" if int(r["committed"] or 0) == 1 else "E"
            print(f"- {card_ref(r['id'])} [{flag}] P{r['priority']} {r['title']}")
        if len(items) > args.limit:
            print(f"  ... +{len(items)-args.limit} more")
    return 0


def load_idea_config(path: Path = IDEA_CONFIG_PATH):
    if not path.exists():
        return {"version": 1, "global": {}, "repos": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def save_idea_config(cfg, path: Path = IDEA_CONFIG_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")


def cmd_idea_goal(con, args):
    cfg = load_idea_config()
    cfg.setdefault("repos", {})
    repo_cfg = cfg["repos"].setdefault(args.repo, {})
    repo_cfg["goal"] = " ".join(args.goal).strip()
    save_idea_config(cfg)
    print(f"OK idea goal set for {args.repo}: {repo_cfg['goal']}")
    return 0


def cmd_idea_route(con, args):
    if args.lane not in {"idea", "development"}:
        print("ERR lane must be idea|development")
        return 1
    cfg = load_idea_config()
    cfg.setdefault("repos", {})
    repo_cfg = cfg["repos"].setdefault(args.repo, {})
    repo_cfg["target_lane"] = args.lane
    repo_cfg["target_status"] = "ready" if args.lane == "development" else "inbox"
    repo_cfg["target_committed"] = 1 if args.lane == "development" else 0
    save_idea_config(cfg)
    print(f"OK idea route set for {args.repo}: lane={repo_cfg['target_lane']} status={repo_cfg['target_status']} committed={repo_cfg['target_committed']}")
    return 0


def cmd_commit(con, args):
    card = find_card(con, args.ref)
    if not card:
        print("ERR unknown card")
        return 1
    value = 1 if args.value.lower() in {"1", "true", "yes", "y", "commit", "committed"} else 0
    set_committed(con, card["id"], value)
    log_event(con, card["id"], args.actor, "committed", {"committed": value, "source": "manual"})
    con.commit()
    print(f"OK {card_ref(card['id'])} committed={value}")
    return 0


def cmd_score(con, args):
    card = find_card(con, args.ref)
    if not card:
        print("ERR unknown card")
        return 1
    if args.score < 0 or args.score > 5:
        print("ERR score must be 0..5")
        return 1
    set_goal_fit(con, card["id"], args.score)
    log_event(con, card["id"], args.actor, "goal_fit_scored", {"score": args.score})
    con.commit()
    print(f"OK {card_ref(card['id'])} goal_fit_score={args.score}")
    return 0


def build_parser():
    p = argparse.ArgumentParser(description="Kanban CLI")
    p.add_argument("--db", default="data/ops.sqlite")
    p.add_argument("--actor", default="agent")
    sub = p.add_subparsers(dest="cmd", required=True)

    n = sub.add_parser("new")
    n.add_argument("title")
    n.add_argument("--type", default="development")
    n.add_argument("--status", default="inbox", choices=VALID_STATUSES)
    n.add_argument("--committed", type=int, default=0)
    n.add_argument("--repo", default=None)
    n.add_argument("--priority", type=int, default=2)
    n.add_argument("--owner", default=None)
    n.add_argument("--due-at", default=None)

    for name in ["approve", "start", "done", "show"]:
        c = sub.add_parser(name)
        c.add_argument("ref")

    b = sub.add_parser("block")
    b.add_argument("ref")
    b.add_argument("reason", nargs="+")
    b.add_argument("--needed-from", default=None)

    bd = sub.add_parser("board")
    bd.add_argument("--limit", type=int, default=8)

    ig = sub.add_parser("idea-goal")
    ig.add_argument("repo")
    ig.add_argument("goal", nargs="+")

    ir = sub.add_parser("idea-route")
    ir.add_argument("repo")
    ir.add_argument("lane")

    cm = sub.add_parser("commit")
    cm.add_argument("ref")
    cm.add_argument("value", nargs="?", default="true")

    sc = sub.add_parser("score")
    sc.add_argument("ref")
    sc.add_argument("score", type=int)

    return p


def main():
    argv = sys.argv[1:]

    # Convenience parser for slash-like input:
    # python kanban_cli.py "/card new Improve docs"
    if len(argv) == 1 and argv[0].startswith("/"):
        raw = argv[0].strip()
        parts = raw.split()
        if not parts:
            print("ERR empty command")
            return 1
        if parts[0] == "/board":
            argv = ["board"]
        elif parts[0] == "/idea-goal" and len(parts) >= 3:
            argv = ["idea-goal", parts[1]] + parts[2:]
        elif parts[0] == "/idea-route" and len(parts) == 3:
            argv = ["idea-route", parts[1], parts[2]]
        elif parts[0] == "/card" and len(parts) >= 2:
            cmd = parts[1]
            rest = parts[2:]
            if cmd in {"new", "block"}:
                argv = [cmd, " ".join(rest)] if cmd == "new" else [cmd] + rest
            else:
                argv = [cmd] + rest
        else:
            print("ERR unsupported slash command")
            return 1

    parser = build_parser()
    args = parser.parse_args(argv)
    Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    con = connect(args.db)
    ensure_schema(con)

    handlers = {
        "new": cmd_new,
        "approve": cmd_approve,
        "start": cmd_start,
        "block": cmd_block,
        "done": cmd_done,
        "show": cmd_show,
        "board": cmd_board,
        "idea-goal": cmd_idea_goal,
        "idea-route": cmd_idea_route,
        "commit": cmd_commit,
        "score": cmd_score,
    }
    rc = handlers[args.cmd](con, args)
    con.close()
    return rc


if __name__ == "__main__":
    sys.exit(main())
