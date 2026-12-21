package db

import (
	"context"
	"database/sql"
	"errors"
	"strings"
	"time"
)

// ---------- Pairing & Telegram Links ----------

func (d *DB) CreatePairingCode(ctx context.Context, userID int64, code string, expiresAt time.Time) error {
	now := time.Now().UTC()
	tx, err := d.sql.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback() }()

	if _, err := tx.ExecContext(ctx, `DELETE FROM pairing_codes WHERE user_id = ? AND used_at IS NULL`, userID); err != nil {
		return err
	}
	if _, err := tx.ExecContext(ctx,
		`INSERT INTO pairing_codes (code, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)`,
		code, userID, formatTime(expiresAt), formatTime(now),
	); err != nil {
		return err
	}
	return tx.Commit()
}

func (d *DB) RedeemPairingCode(ctx context.Context, code string, chatID int64, username string, now time.Time) (int64, error) {
	tx, err := d.sql.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	defer func() { _ = tx.Rollback() }()

	var userID int64
	var expiresAt string
	var usedAt sql.NullString
	err = tx.QueryRowContext(ctx,
		`SELECT user_id, expires_at, used_at FROM pairing_codes WHERE code = ?`,
		code,
	).Scan(&userID, &expiresAt, &usedAt)
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return 0, ErrNotFound
		}
		return 0, err
	}
	if usedAt.Valid && usedAt.String != "" {
		return 0, ErrPairingCodeUsed
	}
	exp := parseTime(expiresAt)
	if exp.IsZero() || !now.Before(exp) {
		return 0, ErrPairingCodeExpire
	}

	if _, err := tx.ExecContext(ctx,
		`UPDATE pairing_codes SET used_at = ?, used_by_chat_id = ? WHERE code = ?`,
		formatTime(now), chatID, code,
	); err != nil {
		return 0, err
	}
	if _, err := tx.ExecContext(ctx, `DELETE FROM telegram_links WHERE chat_id = ?`, chatID); err != nil {
		return 0, err
	}
	if _, err := tx.ExecContext(ctx,
		`INSERT INTO telegram_links (user_id, chat_id, username, alerts_enabled, linked_at)
		 VALUES (?, ?, ?, 1, ?)
		 ON CONFLICT(user_id) DO UPDATE SET chat_id = excluded.chat_id, username = excluded.username, linked_at = excluded.linked_at`,
		userID, chatID, strings.TrimPrefix(strings.TrimSpace(username), "@"), formatTime(now),
	); err != nil {
		return 0, err
	}
	if err := tx.Commit(); err != nil {
		return 0, err
	}
	return userID, nil
}

func (d *DB) GetTelegramLinkByUser(ctx context.Context, userID int64) (*TelegramLink, error) {
	var l TelegramLink
	var alerts int
	var linkedAt string
	err := d.sql.QueryRowContext(ctx,
		`SELECT user_id, chat_id, username, alerts_enabled, linked_at FROM telegram_links WHERE user_id = ?`,
		userID,
	).Scan(&l.UserID, &l.ChatID, &l.Username, &alerts, &linkedAt)
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	l.AlertsEnabled = alerts != 0
	l.LinkedAt = parseTime(linkedAt)
	return &l, nil
}

func (d *DB) GetTelegramLinkByChat(ctx context.Context, chatID int64) (*TelegramLink, error) {
	var l TelegramLink
	var alerts int
	var linkedAt string
	err := d.sql.QueryRowContext(ctx,
		`SELECT user_id, chat_id, username, alerts_enabled, linked_at FROM telegram_links WHERE chat_id = ?`,
		chatID,
	).Scan(&l.UserID, &l.ChatID, &l.Username, &alerts, &linkedAt)
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	l.AlertsEnabled = alerts != 0
	l.LinkedAt = parseTime(linkedAt)
	return &l, nil
}

func (d *DB) DeleteTelegramLink(ctx context.Context, userID int64) error {
	_, err := d.sql.ExecContext(ctx, `DELETE FROM telegram_links WHERE user_id = ?`, userID)
	return err
}

func (d *DB) SetTelegramLinkAlerts(ctx context.Context, userID int64, enabled bool) error {
	v := 0
	if enabled {
		v = 1
	}
	res, err := d.sql.ExecContext(ctx, `UPDATE telegram_links SET alerts_enabled = ? WHERE user_id = ?`, v, userID)
	if err != nil {
		return err
	}
	n, _ := res.RowsAffected()
	if n == 0 {
		return ErrNotFound
	}
	return nil
}

// ---------- Telegram Chats & Watchlists ----------

func (d *DB) UpsertTelegramChat(ctx context.Context, chatID int64, username, firstName string) error {
	now := formatTime(time.Now().UTC())
	_, err := d.sql.ExecContext(ctx,
		`INSERT INTO telegram_chats (chat_id, username, first_name, alerts_enabled, last_seen_at, created_at)
		 VALUES (?, ?, ?, 1, ?, ?)
		 ON CONFLICT(chat_id) DO UPDATE SET
			username = CASE WHEN excluded.username = '' THEN telegram_chats.username ELSE excluded.username END,
			first_name = CASE WHEN excluded.first_name = '' THEN telegram_chats.first_name ELSE excluded.first_name END,
			last_seen_at = excluded.last_seen_at`,
		chatID, strings.TrimPrefix(strings.TrimSpace(username), "@"), strings.TrimSpace(firstName), now, now,
	)
	return err
}

func (d *DB) SetTelegramChatAlerts(ctx context.Context, chatID int64, enabled bool) error {
	v := 0
	if enabled {
		v = 1
	}
	if _, err := d.sql.ExecContext(ctx, `UPDATE telegram_chats SET alerts_enabled = ? WHERE chat_id = ?`, v, chatID); err != nil {
		return err
	}
	_, _ = d.sql.ExecContext(ctx, `UPDATE telegram_links SET alerts_enabled = ? WHERE chat_id = ?`, v, chatID)
	return nil
}

func (d *DB) ListTelegramAlertChats(ctx context.Context) ([]TelegramChat, error) {
	return d.queryTelegramChats(ctx,
		`SELECT chat_id, username, first_name, alerts_enabled, last_seen_at, created_at
		 FROM telegram_chats WHERE alerts_enabled = 1 ORDER BY chat_id ASC`)
}

func (d *DB) ListAllTelegramChats(ctx context.Context) ([]TelegramChat, error) {
	return d.queryTelegramChats(ctx,
		`SELECT chat_id, username, first_name, alerts_enabled, last_seen_at, created_at
		 FROM telegram_chats ORDER BY chat_id ASC`)
}

func (d *DB) queryTelegramChats(ctx context.Context, query string) ([]TelegramChat, error) {
	rows, err := d.sql.QueryContext(ctx, query)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make([]TelegramChat, 0)
	for rows.Next() {
		var c TelegramChat
		var alerts int
		var lastSeen, created string
		if err := rows.Scan(&c.ChatID, &c.Username, &c.FirstName, &alerts, &lastSeen, &created); err != nil {
			return nil, err
		}
		c.AlertsEnabled = alerts != 0
		c.LastSeenAt = parseTime(lastSeen)
		c.CreatedAt = parseTime(created)
		out = append(out, c)
	}
	return out, rows.Err()
}

func (d *DB) AddTelegramWatch(ctx context.Context, chatID int64, symbol string) error {
	now := formatTime(time.Now().UTC())
	_, err := d.sql.ExecContext(ctx,
		`INSERT OR IGNORE INTO telegram_watchlists (chat_id, symbol, created_at) VALUES (?, ?, ?)`,
		chatID, symbol, now,
	)
	return err
}

func (d *DB) RemoveTelegramWatch(ctx context.Context, chatID int64, symbol string) (bool, error) {
	res, err := d.sql.ExecContext(ctx, `DELETE FROM telegram_watchlists WHERE chat_id = ? AND symbol = ?`, chatID, symbol)
	if err != nil {
		return false, err
	}
	n, _ := res.RowsAffected()
	return n > 0, nil
}

func (d *DB) ListTelegramWatchlist(ctx context.Context, chatID int64) ([]string, error) {
	rows, err := d.sql.QueryContext(ctx,
		`SELECT symbol FROM telegram_watchlists WHERE chat_id = ? ORDER BY symbol ASC`,
		chatID,
	)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make([]string, 0)
	for rows.Next() {
		var s string
		if err := rows.Scan(&s); err != nil {
			return nil, err
		}
		out = append(out, s)
	}
	return out, rows.Err()
}
