PRAGMA foreign_keys = ON;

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
  goal_fit_score INTEGER,
  archived_at TEXT,
  archive_reason TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS card_context (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  card_id INTEGER NOT NULL,
  source_msg_id TEXT,
  channel TEXT,
  requester TEXT,
  notes_json TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  FOREIGN KEY(card_id) REFERENCES cards(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS card_tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  card_id INTEGER NOT NULL,
  kind TEXT NOT NULL,
  payload_json TEXT,
  state TEXT NOT NULL CHECK (state IN ('queued','running','done','failed','blocked')) DEFAULT 'queued',
  run_after TEXT,
  attempts INTEGER NOT NULL DEFAULT 0,
  last_error TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now')),
  FOREIGN KEY(card_id) REFERENCES cards(id) ON DELETE CASCADE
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

CREATE INDEX IF NOT EXISTS idx_cards_status_priority_created ON cards(status, priority, created_at);
CREATE INDEX IF NOT EXISTS idx_card_tasks_state_run_after ON card_tasks(state, run_after);
CREATE INDEX IF NOT EXISTS idx_card_events_card_id_ts ON card_events(card_id, ts);
