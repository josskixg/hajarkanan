package api

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"

	"hajarkanan/backend/internal/auth"
	"hajarkanan/backend/internal/config"
	"hajarkanan/backend/internal/db"
	"hajarkanan/backend/internal/inference"
	"hajarkanan/backend/internal/snapshot"
)

func setupTestServer(t *testing.T) (*Server, *db.DB, http.Handler) {
	t.Helper()
	tmp := t.TempDir()
	exportDir := filepath.Join(tmp, "export")
	modelsDir := filepath.Join(tmp, "models")
	_ = os.MkdirAll(filepath.Join(exportDir, "stocks"), 0o755)
	_ = os.MkdirAll(modelsDir, 0o755)

	snapJSON := `{
		"schema_version": 1,
		"as_of_date": "2026-12-18",
		"feature_names": ["ret_1d"],
		"available_dates": ["2026-12-18"],
		"rows": [
			{"symbol": "BBCA", "date": "2026-12-18", "close": 9600, "change_pct": 1.5, "value_idr": 600000000000, "median_value_20d": 590000000000, "in_liquid_universe": true},
			{"symbol": "TLKM", "date": "2026-12-18", "close": 3200, "change_pct": -0.5, "value_idr": 200000000000, "median_value_20d": 190000000000, "in_liquid_universe": true},
			{"symbol": "ZINC", "date": "2026-12-18", "close": 50, "change_pct": 0, "value_idr": 10000000, "median_value_20d": 20000000, "in_liquid_universe": false}
		]
	}`
	_ = os.WriteFile(filepath.Join(exportDir, "feature_snapshot.json"), []byte(snapJSON), 0o644)

	store, err := db.Open(filepath.Join(tmp, "app.db"))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = store.Close() })

	loader := snapshot.NewLoader(exportDir)
	if err := loader.Reload(); err != nil {
		t.Fatal(err)
	}
	_ = store.SaveDailyScores(context.Background(), []db.DailyScore{
		{AsOfDate: "2026-12-18", Symbol: "BBCA", ScoreComposite: 0.78, SignalLabel: "strong_buy", InLiquidUniverse: true, Scores: map[string]float64{"m1": 0.78}},
		{AsOfDate: "2026-12-18", Symbol: "TLKM", ScoreComposite: 0.45, SignalLabel: "neutral", InLiquidUniverse: true, Scores: map[string]float64{"m1": 0.45}},
	})

	cfg := config.Config{
		CORSAllowedOrigins: []string{"http://localhost:5173"},
		SessionTTL:         24 * 60 * 60 * 1e9,
		PythonDailyCmd:     "echo ok",
	}
	eng := inference.NewEngine(modelsDir, "", store)
	eng.Reload(context.Background())

	srv := NewServer(cfg, store, loader, eng, nil, nil)
	return srv, store, srv.Handler()
}

func doJSON(h http.Handler, method, target string, body any, cookie *http.Cookie, origin string) *httptest.ResponseRecorder {
	var buf bytes.Buffer
	if body != nil {
		_ = json.NewEncoder(&buf).Encode(body)
	}
	req := httptest.NewRequest(method, target, &buf)
	req.Header.Set("Content-Type", "application/json")
	if cookie != nil {
		req.AddCookie(cookie)
	}
	if origin != "" {
		req.Header.Set("Origin", origin)
	}
	rr := httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	return rr
}

func TestHealthAndCORS(t *testing.T) {
	_, _, h := setupTestServer(t)

	rr := doJSON(h, http.MethodGet, "/api/v1/health", nil, nil, "http://localhost:5173")
	if rr.Code != http.StatusOK {
		t.Fatalf("health expected 200, got %d", rr.Code)
	}
	if got := rr.Header().Get("Access-Control-Allow-Origin"); got != "http://localhost:5173" {
		t.Fatalf("expected CORS origin header, got %q", got)
	}
	if rr.Header().Get("Access-Control-Allow-Credentials") != "true" {
		t.Fatal("expected credentials header")
	}

	// Disallowed origin on state-changing request -> 403.
	bad := doJSON(h, http.MethodPost, "/api/v1/auth/login", map[string]string{"email": "a@b.com", "password": "x"}, nil, "https://evil.example")
	if bad.Code != http.StatusForbidden {
		t.Fatalf("expected 403 for disallowed origin, got %d", bad.Code)
	}
}

func TestAuthScreenerWatchlistAndAdminGuard(t *testing.T) {
	_, store, h := setupTestServer(t)

	// Unauthenticated screener -> 401.
	if rr := doJSON(h, http.MethodGet, "/api/v1/screener", nil, nil, ""); rr.Code != http.StatusUnauthorized {
		t.Fatalf("expected 401 unauth screener, got %d", rr.Code)
	}

	// Register regular user.
	reg := doJSON(h, http.MethodPost, "/api/v1/auth/register", map[string]string{
		"email": "user@example.com", "password": "password123", "display_name": "Trader",
	}, nil, "http://localhost:5173")
	if reg.Code != http.StatusCreated {
		t.Fatalf("register expected 201, got %d: %s", reg.Code, reg.Body.String())
	}
	var sessionCookie *http.Cookie
	for _, c := range reg.Result().Cookies() {
		if c.Name == auth.SessionCookieName {
			sessionCookie = c
		}
	}
	if sessionCookie == nil || !sessionCookie.HttpOnly {
		t.Fatalf("expected HttpOnly %s cookie", auth.SessionCookieName)
	}

	// Screener filtering & sorting.
	scr := doJSON(h, http.MethodGet, "/api/v1/screener?only_liquid=true&sort=score_composite&dir=desc", nil, sessionCookie, "")
	if scr.Code != http.StatusOK {
		t.Fatalf("screener expected 200, got %d", scr.Code)
	}
	var scrBody struct {
		Total int              `json:"total"`
		Items []map[string]any `json:"items"`
	}
	_ = json.Unmarshal(scr.Body.Bytes(), &scrBody)
	if scrBody.Total != 2 || scrBody.Items[0]["symbol"] != "BBCA" {
		t.Fatalf("unexpected screener body: %+v", scrBody)
	}

	// Watchlist CRUD.
	add := doJSON(h, http.MethodPost, "/api/v1/watchlist", map[string]string{"symbol": "TLKM", "notes": "dividen"}, sessionCookie, "")
	if add.Code != http.StatusCreated {
		t.Fatalf("watchlist add expected 201, got %d", add.Code)
	}
	onlyW := doJSON(h, http.MethodGet, "/api/v1/screener?only_watched=true", nil, sessionCookie, "")
	var onlyWBody struct {
		Total int `json:"total"`
	}
	_ = json.Unmarshal(onlyW.Body.Bytes(), &onlyWBody)
	if onlyWBody.Total != 1 {
		t.Fatalf("expected 1 watched item in screener, got %d", onlyWBody.Total)
	}
	del := doJSON(h, http.MethodDelete, "/api/v1/watchlist/TLKM", nil, sessionCookie, "")
	if del.Code != http.StatusOK {
		t.Fatalf("watchlist delete expected 200, got %d", del.Code)
	}

	// Regular user blocked from admin endpoints -> 403.
	if rr := doJSON(h, http.MethodPost, "/api/v1/admin/models/reload", nil, sessionCookie, ""); rr.Code != http.StatusForbidden {
		t.Fatalf("expected 403 for non-admin reload, got %d", rr.Code)
	}
	if rr := doJSON(h, http.MethodPost, "/api/v1/admin/pipeline/run", nil, sessionCookie, ""); rr.Code != http.StatusForbidden {
		t.Fatalf("expected 403 for non-admin pipeline run, got %d", rr.Code)
	}

	// Create admin & login -> 200 on models/reload.
	pwHash, _ := auth.HashPassword("adminpass123")
	if _, err := store.CreateUser(context.Background(), "admin@example.com", pwHash, "Admin", "admin"); err != nil {
		t.Fatal(err)
	}
	login := doJSON(h, http.MethodPost, "/api/v1/auth/login", map[string]string{
		"email": "admin@example.com", "password": "adminpass123",
	}, nil, "")
	var adminCookie *http.Cookie
	for _, c := range login.Result().Cookies() {
		if c.Name == auth.SessionCookieName {
			adminCookie = c
		}
	}
	if rr := doJSON(h, http.MethodPost, "/api/v1/admin/models/reload", nil, adminCookie, ""); rr.Code != http.StatusOK {
		t.Fatalf("expected 200 for admin reload, got %d", rr.Code)
	}
}

func TestSplitCommandArgs(t *testing.T) {
	args, err := splitCommandArgs(`uv run --directory "ml dir" hajarkanan-ml daily`)
	if err != nil {
		t.Fatalf("splitCommandArgs error: %v", err)
	}
	if len(args) != 6 || args[3] != "ml dir" {
		t.Fatalf("unexpected args: %#v", args)
	}
	if _, err := splitCommandArgs(`bad "unclosed`); err == nil {
		t.Fatal("expected error for unclosed quote")
	}
}
