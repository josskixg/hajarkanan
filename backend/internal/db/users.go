package db

import (
	"context"
	"database/sql"
	"errors"
	"strings"
	"time"
)

// ---------- Users ----------

func (d *DB) CreateUser(ctx context.Context, email, passwordHash, displayName, role string) (*User, error) {
	email = strings.ToLower(strings.TrimSpace(email))
	if role != "admin" {
		role = "user"
	}
	now := time.Now().UTC()
	res, err := d.sql.ExecContext(ctx,
		`INSERT INTO users (email, password_hash, display_name, role, created_at, updated_at)
		 VALUES (?, ?, ?, ?, ?, ?)`,
		email, passwordHash, strings.TrimSpace(displayName), role, formatTime(now), formatTime(now),
	)
	if err != nil {
		if strings.Contains(strings.ToLower(err.Error()), "unique") {
			return nil, ErrAlreadyExists
		}
		return nil, err
	}
	id, err := res.LastInsertId()
	if err != nil {
		return nil, err
	}
	return &User{
		ID:           id,
		Email:        email,
		PasswordHash: passwordHash,
		DisplayName:  strings.TrimSpace(displayName),
		Role:         role,
		CreatedAt:    now,
		UpdatedAt:    now,
	}, nil
}

func (d *DB) GetUserByEmail(ctx context.Context, email string) (*User, error) {
	row := d.sql.QueryRowContext(ctx,
		`SELECT id, email, password_hash, display_name, role, created_at, updated_at
		 FROM users WHERE email = ?`,
		strings.ToLower(strings.TrimSpace(email)),
	)
	return scanUser(row)
}

func (d *DB) GetUserByID(ctx context.Context, id int64) (*User, error) {
	row := d.sql.QueryRowContext(ctx,
		`SELECT id, email, password_hash, display_name, role, created_at, updated_at
		 FROM users WHERE id = ?`,
		id,
	)
	return scanUser(row)
}

func (d *DB) HasAdminUser(ctx context.Context) (bool, error) {
	var count int
	if err := d.sql.QueryRowContext(ctx, `SELECT COUNT(1) FROM users WHERE role = 'admin'`).Scan(&count); err != nil {
		return false, err
	}
	return count > 0, nil
}

func scanUser(row *sql.Row) (*User, error) {
	var u User
	var created, updated string
	if err := row.Scan(&u.ID, &u.Email, &u.PasswordHash, &u.DisplayName, &u.Role, &created, &updated); err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	u.CreatedAt = parseTime(created)
	u.UpdatedAt = parseTime(updated)
	return &u, nil
}

// ---------- Sessions ----------

func (d *DB) CreateSession(ctx context.Context, userID int64, tokenHash string, expiresAt time.Time) error {
	now := time.Now().UTC()
	_, err := d.sql.ExecContext(ctx,
		`INSERT INTO sessions (user_id, token_hash, expires_at, created_at) VALUES (?, ?, ?, ?)`,
		userID, tokenHash, formatTime(expiresAt), formatTime(now),
	)
	return err
}

func (d *DB) GetUserBySessionHash(ctx context.Context, tokenHash string, now time.Time) (*User, error) {
	var u User
	var expiresAt, created, updated string
	err := d.sql.QueryRowContext(ctx,
		`SELECT u.id, u.email, u.password_hash, u.display_name, u.role, u.created_at, u.updated_at, s.expires_at
		 FROM sessions s
		 JOIN users u ON u.id = s.user_id
		 WHERE s.token_hash = ?`,
		tokenHash,
	).Scan(&u.ID, &u.Email, &u.PasswordHash, &u.DisplayName, &u.Role, &created, &updated, &expiresAt)
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	exp := parseTime(expiresAt)
	if exp.IsZero() || !now.Before(exp) {
		_, _ = d.sql.ExecContext(ctx, `DELETE FROM sessions WHERE token_hash = ?`, tokenHash)
		return nil, ErrNotFound
	}
	u.CreatedAt = parseTime(created)
	u.UpdatedAt = parseTime(updated)
	return &u, nil
}

func (d *DB) DeleteSession(ctx context.Context, tokenHash string) error {
	_, err := d.sql.ExecContext(ctx, `DELETE FROM sessions WHERE token_hash = ?`, tokenHash)
	return err
}

func (d *DB) PruneExpiredSessions(ctx context.Context, now time.Time) error {
	_, err := d.sql.ExecContext(ctx, `DELETE FROM sessions WHERE expires_at <= ?`, formatTime(now))
	return err
}

// ---------- Watchlists (Web) ----------

func (d *DB) ListWatchlist(ctx context.Context, userID int64) ([]WatchlistItem, error) {
	rows, err := d.sql.QueryContext(ctx,
		`SELECT user_id, symbol, notes, created_at FROM watchlists WHERE user_id = ? ORDER BY symbol ASC`,
		userID,
	)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	out := make([]WatchlistItem, 0)
	for rows.Next() {
		var it WatchlistItem
		var created string
		if err := rows.Scan(&it.UserID, &it.Symbol, &it.Notes, &created); err != nil {
			return nil, err
		}
		it.CreatedAt = parseTime(created)
		out = append(out, it)
	}
	return out, rows.Err()
}

func (d *DB) WatchlistSymbols(ctx context.Context, userID int64) (map[string]bool, error) {
	items, err := d.ListWatchlist(ctx, userID)
	if err != nil {
		return nil, err
	}
	m := make(map[string]bool, len(items))
	for _, it := range items {
		m[it.Symbol] = true
	}
	return m, nil
}

func (d *DB) UpsertWatchlistItem(ctx context.Context, userID int64, symbol, notes string) (*WatchlistItem, error) {
	now := time.Now().UTC()
	_, err := d.sql.ExecContext(ctx,
		`INSERT INTO watchlists (user_id, symbol, notes, created_at)
		 VALUES (?, ?, ?, ?)
		 ON CONFLICT(user_id, symbol) DO UPDATE SET notes = excluded.notes`,
		userID, symbol, strings.TrimSpace(notes), formatTime(now),
	)
	if err != nil {
		return nil, err
	}
	var it WatchlistItem
	var created string
	if err := d.sql.QueryRowContext(ctx,
		`SELECT user_id, symbol, notes, created_at FROM watchlists WHERE user_id = ? AND symbol = ?`,
		userID, symbol,
	).Scan(&it.UserID, &it.Symbol, &it.Notes, &created); err != nil {
		return nil, err
	}
	it.CreatedAt = parseTime(created)
	return &it, nil
}

func (d *DB) DeleteWatchlistItem(ctx context.Context, userID int64, symbol string) (bool, error) {
	res, err := d.sql.ExecContext(ctx, `DELETE FROM watchlists WHERE user_id = ? AND symbol = ?`, userID, symbol)
	if err != nil {
		return false, err
	}
	n, _ := res.RowsAffected()
	return n > 0, nil
}
