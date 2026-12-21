package snapshot

import (
	"os"
	"path/filepath"
	"testing"
)

func TestValidateSymbolRejectsTraversal(t *testing.T) {
	bad := []string{"", "../etc/passwd", "..\\secret", "A", "TOOLONGSYMBOL", "BBCA.JK", "BB CA", "bb/ca"}
	for _, sym := range bad {
		if _, err := ValidateSymbol(sym); err == nil {
			t.Fatalf("expected error for symbol %q", sym)
		}
	}
	good, err := ValidateSymbol("  bbca ")
	if err != nil || good != "BBCA" {
		t.Fatalf("expected BBCA, got %q err=%v", good, err)
	}
}

func TestLoaderReloadAndStockHistory(t *testing.T) {
	dir := t.TempDir()
	if err := os.MkdirAll(filepath.Join(dir, "stocks"), 0o755); err != nil {
		t.Fatal(err)
	}
	snapJSON := `{
		"schema_version": 1,
		"generated_at": "2026-12-20T10:00:00Z",
		"as_of_date": "2026-12-18",
		"feature_names": ["ret_1d"],
		"available_dates": ["2026-12-18"],
		"rows": [{
			"symbol": "BBCA", "date": "2026-12-18", "close": 9600,
			"value_idr": 600000000000, "median_value_20d": 590000000000,
			"in_liquid_universe": true, "features": {"ret_1d": 0.01}, "feature_vector": [0.01]
		}]
	}`
	if err := os.WriteFile(filepath.Join(dir, "feature_snapshot.json"), []byte(snapJSON), 0o644); err != nil {
		t.Fatal(err)
	}
	stockJSON := `{
		"symbol": "BBCA",
		"as_of_date": "2026-12-18",
		"bars": [
			{"date": "2026-12-16", "close": 9400},
			{"date": "2026-12-17", "close": 9500},
			{"date": "2026-12-18", "close": 9600}
		]
	}`
	if err := os.WriteFile(filepath.Join(dir, "stocks", "BBCA.json"), []byte(stockJSON), 0o644); err != nil {
		t.Fatal(err)
	}

	loader := NewLoader(dir)
	if err := loader.Reload(); err != nil {
		t.Fatalf("Reload failed: %v", err)
	}
	if !loader.IsLoaded() {
		t.Fatal("expected loader.IsLoaded() == true")
	}
	if _, ok := loader.RowBySymbol("bbca"); !ok {
		t.Fatal("expected BBCA row")
	}
	hist, err := loader.StockHistory("BBCA", 2)
	if err != nil || len(hist.Bars) != 2 || hist.Bars[0].Date != "2026-12-17" {
		t.Fatalf("unexpected stock history slice: %+v err=%v", hist, err)
	}
	if _, err := loader.StockHistory("../feature_snapshot", 10); err != ErrInvalidSymbol {
		t.Fatalf("expected ErrInvalidSymbol for traversal, got %v", err)
	}
}
