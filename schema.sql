CREATE TABLE IF NOT EXISTS watches (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, url TEXT NOT NULL, kind TEXT NOT NULL, selector TEXT NOT NULL DEFAULT '', phrase TEXT NOT NULL DEFAULT '',
 current_value TEXT, previous_value TEXT, status TEXT NOT NULL DEFAULT 'pending', checked_at TEXT, successful_at TEXT, changed_at TEXT, error TEXT,
 created_at TEXT NOT NULL
);
--> statement-breakpoint
CREATE TABLE IF NOT EXISTS checks (
 id INTEGER PRIMARY KEY AUTOINCREMENT, watch_id TEXT NOT NULL, checked_at TEXT NOT NULL, status TEXT NOT NULL, previous_value TEXT, observed_value TEXT, error TEXT
);
--> statement-breakpoint
CREATE INDEX IF NOT EXISTS checks_watch_time ON checks(watch_id, checked_at DESC);
