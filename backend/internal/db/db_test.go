package db

import (
	"context"
	"errors"
	"path/filepath"
	"testing"
	"time"
)

func openTestDB(t *testing.T) *DB {
	t.Helper()
	p := filepath.Join(t.TempDir(), "test.db")
	store, err := Open(p)
	if err != nil {
		t.Fatalf("Open test db: %v", err)
	}
	t.Cleanup(func() { _ = store.Close() })
	return store
}

func TestUsersSessionsAndExpiry(t *testing.T) {
	ctx := context.Background()
	store := openTestDB(t)

	u, err := store.CreateUser(ctx, "Alice@Example.com", "$argon2id$dummy", "Alice", "user")
	if err != nil {
		t.Fatalf("CreateUser: %v", err)
	}
	if u.Email != "alice@example.com" {
		t.Fatalf("expected lowercase email, got %q", u.Email)
	}
	if _, err := store.CreateUser(ctx, "alice@example.com", "x", "Dup", "user"); !errors.Is(err, ErrAlreadyExists) {
		t.Fatalf("expected ErrAlreadyExists, got %v", err)
	}

	now := time.Now().UTC()
	if err := store.CreateSession(ctx, u.ID, "hash-valid", now.Add(time.Hour)); err != nil {
		t.Fatalf("CreateSession valid: %v", err)
	}
	if err := store.CreateSession(ctx, u.ID, "hash-expired", now.Add(-time.Minute)); err != nil {
		t.Fatalf("CreateSession expired: %v", err)
	}

	got, err := store.GetUserBySessionHash(ctx, "hash-valid", now)
	if err != nil || got.ID != u.ID {
		t.Fatalf("expected valid session user, got %v err=%v", got, err)
	}
	if _, err := store.GetUserBySessionHash(ctx, "hash-expired", now); !errors.Is(err, ErrNotFound) {
		t.Fatalf("expected ErrNotFound for expired session, got %v", err)
	}
	if err := store.DeleteSession(ctx, "hash-valid"); err != nil {
		t.Fatalf("DeleteSession: %v", err)
	}
	if _, err := store.GetUserBySessionHash(ctx, "hash-valid", now); !errors.Is(err, ErrNotFound) {
		t.Fatalf("expected ErrNotFound after delete, got %v", err)
	}
}

func TestPairingCodeSingleUseAndExpiry(t *testing.T) {
	ctx := context.Background()
	store := openTestDB(t)
	u, err := store.CreateUser(ctx, "bob@example.com", "hash", "Bob", "user")
	if err != nil {
		t.Fatalf("CreateUser: %v", err)
	}
	now := time.Now().UTC()

	// Valid single-use redemption.
	if err := store.CreatePairingCode(ctx, u.ID, "ABCD2345", now.Add(15*time.Minute)); err != nil {
		t.Fatalf("CreatePairingCode: %v", err)
	}
	uid, err := store.RedeemPairingCode(ctx, "ABCD2345", 123456789, "@bob", now)
	if err != nil || uid != u.ID {
		t.Fatalf("RedeemPairingCode failed: uid=%d err=%v", uid, err)
	}
	if _, err := store.RedeemPairingCode(ctx, "ABCD2345", 999, "@other", now); !errors.Is(err, ErrPairingCodeUsed) {
		t.Fatalf("expected ErrPairingCodeUsed, got %v", err)
	}

	link, err := store.GetTelegramLinkByUser(ctx, u.ID)
	if err != nil || link.ChatID != 123456789 || link.Username != "bob" {
		t.Fatalf("unexpected telegram link: %+v err=%v", link, err)
	}

	// Expired code rejection.
	if err := store.CreatePairingCode(ctx, u.ID, "WXYZ6789", now.Add(-time.Second)); err != nil {
		t.Fatalf("CreatePairingCode expired: %v", err)
	}
	if _, err := store.RedeemPairingCode(ctx, "WXYZ6789", 123456789, "bob", now); !errors.Is(err, ErrPairingCodeExpire) {
		t.Fatalf("expected ErrPairingCodeExpire, got %v", err)
	}
}

func TestWatchlistScoresAndJobsCRUD(t *testing.T) {
	ctx := context.Background()
	store := openTestDB(t)
	u, _ := store.CreateUser(ctx, "c@example.com", "h", "C", "user")

	if _, err := store.UpsertWatchlistItem(ctx, u.ID, "BBCA", "bank core"); err != nil {
		t.Fatalf("UpsertWatchlistItem: %v", err)
	}
	if _, err := store.UpsertWatchlistItem(ctx, u.ID, "BBCA", "updated"); err != nil {
		t.Fatalf("UpsertWatchlistItem update: %v", err)
	}
	wl, err := store.ListWatchlist(ctx, u.ID)
	if err != nil || len(wl) != 1 || wl[0].Notes != "updated" {
		t.Fatalf("unexpected watchlist: %+v err=%v", wl, err)
	}
	deleted, err := store.DeleteWatchlistItem(ctx, u.ID, "BBCA")
	if err != nil || !deleted {
		t.Fatalf("DeleteWatchlistItem failed: deleted=%v err=%v", deleted, err)
	}

	if err := store.SaveDailyScores(ctx, []DailyScore{{
		AsOfDate:         "2026-12-18",
		Symbol:           "BBCA",
		ScoreComposite:   0.75,
		SignalLabel:      "strong_buy",
		AnomalyFlag:      false,
		Scores:           map[string]float64{"m1": 0.75},
		ClosePrice:       9600,
		ValueIDR:         6e11,
		ChangePct:        1.2,
		InLiquidUniverse: true,
	}}); err != nil {
		t.Fatalf("SaveDailyScores: %v", err)
	}
	scores, err := store.ListDailyScoresByDate(ctx, "2026-12-18")
	if err != nil || len(scores) != 1 || scores["BBCA"].SignalLabel != "strong_buy" {
		t.Fatalf("unexpected scores: %+v err=%v", scores, err)
	}

	job, err := store.CreatePipelineJob(ctx, "admin_api", "echo hi")
	if err != nil {
		t.Fatalf("CreatePipelineJob: %v", err)
	}
	if err := store.FinishPipelineJob(ctx, job.ID, "succeeded", "ok", ""); err != nil {
		t.Fatalf("FinishPipelineJob: %v", err)
	}
	latest, err := store.GetLatestPipelineJob(ctx)
	if err != nil || latest.Status != "succeeded" {
		t.Fatalf("unexpected latest job: %+v err=%v", latest, err)
	}
}
