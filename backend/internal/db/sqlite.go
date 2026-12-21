package db

import (
	"context"
	"database/sql"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"

	_ "modernc.org/sqlite"
)

type DB struct {
	sql *sql.DB
}

func Open(path string) (*DB, error) {
	if path != ":memory:" && !strings.HasPrefix(path, "file:") {
		dir := filepath.Dir(path)
		if err := os.MkdirAll(dir, 0o755); err != nil {
			return nil, fmt.Errorf("create sqlite dir %s: %w", dir, err)
		}
	}

	dsn := path
	if path != ":memory:" && !strings.Contains(path, "?") {
		dsn = path + "?_pragma=busy_timeout(5000)&_pragma=journal_mode(WAL)&_pragma=foreign_keys(ON)&_pragma=synchronous(NORMAL)"
	}

	sqlDB, err := sql.Open("sqlite", dsn)
	if err != nil {
		return nil, fmt.Errorf("open sqlite %s: %w", path, err)
	}
	// SQLite works best with a single writer connection pool in-process.
	sqlDB.SetMaxOpenConns(1)
	sqlDB.SetMaxIdleConns(1)
	sqlDB.SetConnMaxLifetime(0)

	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	if err := sqlDB.PingContext(ctx); err != nil {
		_ = sqlDB.Close()
		return nil, fmt.Errorf("ping sqlite: %w", err)
	}

	d := &DB{sql: sqlDB}
	if err := d.migrate(ctx); err != nil {
		_ = sqlDB.Close()
		return nil, fmt.Errorf("migrate sqlite: %w", err)
	}
	return d, nil
}

func (d *DB) Close() error {
	if d == nil || d.sql == nil {
		return nil
	}
	return d.sql.Close()
}

func (d *DB) Ping(ctx context.Context) error {
	return d.sql.PingContext(ctx)
}

func (d *DB) SQL() *sql.DB {
	return d.sql
}

func (d *DB) migrate(ctx context.Context) error {
	if _, err := d.sql.ExecContext(ctx, `PRAGMA foreign_keys = ON;`); err != nil {
		return err
	}
	const schema = `
CREATE TABLE IF NOT EXISTS users (
	id INTEGER PRIMARY KEY AUTOINCREMENT,
	email TEXT NOT NULL UNIQUE COLLATE NOCASE,
	password_hash TEXT NOT NULL,
	display_name TEXT NOT NULL DEFAULT '',
	role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
	created_at TEXT NOT NULL,
	updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
	id INTEGER PRIMARY KEY AUTOINCREMENT,
	user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
	token_hash TEXT NOT NULL UNIQUE,
	expires_at TEXT NOT NULL,
	created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions(expires_at);

CREATE TABLE IF NOT EXISTS watchlists (
	user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
	symbol TEXT NOT NULL,
	notes TEXT NOT NULL DEFAULT '',
	created_at TEXT NOT NULL,
	PRIMARY KEY (user_id, symbol)
);

CREATE TABLE IF NOT EXISTS pairing_codes (
	code TEXT PRIMARY KEY,
	user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
	expires_at TEXT NOT NULL,
	used_at TEXT,
	used_by_chat_id INTEGER,
	created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pairing_codes_user_id ON pairing_codes(user_id);

CREATE TABLE IF NOT EXISTS telegram_links (
	user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
	chat_id INTEGER NOT NULL UNIQUE,
	username TEXT NOT NULL DEFAULT '',
	alerts_enabled INTEGER NOT NULL DEFAULT 1,
	linked_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS telegram_chats (
	chat_id INTEGER PRIMARY KEY,
	username TEXT NOT NULL DEFAULT '',
	first_name TEXT NOT NULL DEFAULT '',
	alerts_enabled INTEGER NOT NULL DEFAULT 1,
	last_seen_at TEXT NOT NULL,
	created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS telegram_watchlists (
	chat_id INTEGER NOT NULL REFERENCES telegram_chats(chat_id) ON DELETE CASCADE,
	symbol TEXT NOT NULL,
	created_at TEXT NOT NULL,
	PRIMARY KEY (chat_id, symbol)
);

CREATE TABLE IF NOT EXISTS scores_daily (
	as_of_date TEXT NOT NULL,
	symbol TEXT NOT NULL,
	score_composite REAL NOT NULL,
	signal_label TEXT NOT NULL,
	anomaly_flag INTEGER NOT NULL DEFAULT 0,
	scores_json TEXT NOT NULL DEFAULT '{}',
	close_price REAL,
	value_idr REAL,
	change_pct REAL,
	in_liquid_universe INTEGER NOT NULL DEFAULT 0,
	computed_at TEXT NOT NULL,
	PRIMARY KEY (as_of_date, symbol)
);
CREATE INDEX IF NOT EXISTS idx_scores_daily_date_score ON scores_daily(as_of_date, score_composite DESC);

CREATE TABLE IF NOT EXISTS alert_logs (
	id INTEGER PRIMARY KEY AUTOINCREMENT,
	chat_id INTEGER NOT NULL,
	alert_type TEXT NOT NULL,
	as_of_date TEXT NOT NULL DEFAULT '',
	status TEXT NOT NULL,
	error_detail TEXT NOT NULL DEFAULT '',
	sent_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_alert_logs_date_chat ON alert_logs(as_of_date, chat_id);

CREATE TABLE IF NOT EXISTS model_runs (
	id INTEGER PRIMARY KEY AUTOINCREMENT,
	model_id TEXT NOT NULL,
	version TEXT NOT NULL DEFAULT '',
	status TEXT NOT NULL,
	max_abs_diff REAL,
	parity_ok INTEGER NOT NULL DEFAULT 0,
	detail TEXT NOT NULL DEFAULT '',
	loaded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pipeline_jobs (
	id INTEGER PRIMARY KEY AUTOINCREMENT,
	trigger_source TEXT NOT NULL,
	status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
	command TEXT NOT NULL DEFAULT '',
	output_tail TEXT NOT NULL DEFAULT '',
	error_message TEXT NOT NULL DEFAULT '',
	started_at TEXT NOT NULL,
	finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_pipeline_jobs_started ON pipeline_jobs(started_at DESC);
`
	if _, err := d.sql.ExecContext(ctx, schema); err != nil {
		return err
	}
	return nil
}

func formatTime(t time.Time) string {
	return t.UTC().Format(time.RFC3339Nano)
}

func parseTime(s string) time.Time {
	if s == "" {
		return time.Time{}
	}
	if t, err := time.Parse(time.RFC3339Nano, s); err == nil {
		return t
	}
	if t, err := time.Parse(time.RFC3339, s); err == nil {
		return t
	}
	return time.Time{}
}
