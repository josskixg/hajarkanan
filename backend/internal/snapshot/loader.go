package snapshot

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"sync"
)

var (
	ErrInvalidSymbol = errors.New("invalid stock symbol")
	ErrNotFound      = errors.New("snapshot artifact not found")
	symbolRe         = regexp.MustCompile(`^[A-Z0-9]{2,10}$`)
)

func ValidateSymbol(sym string) (string, error) {
	s := strings.ToUpper(strings.TrimSpace(sym))
	if !symbolRe.MatchString(s) {
		return "", ErrInvalidSymbol
	}
	return s, nil
}

type FeatureSnapshot struct {
	SchemaVersion  int          `json:"schema_version"`
	GeneratedAt    string       `json:"generated_at"`
	AsOfDate       string       `json:"as_of_date"`
	FeatureNames   []string     `json:"feature_names"`
	AvailableDates []string     `json:"available_dates"`
	Rows           []SnapshotRow `json:"rows"`
}

type SnapshotRow struct {
	Symbol             string              `json:"symbol"`
	Date               string              `json:"date"`
	Open               float64             `json:"open"`
	High               float64             `json:"high"`
	Low                float64             `json:"low"`
	Close              float64             `json:"close"`
	AdjClose           float64             `json:"adj_close"`
	ChangePct          float64             `json:"change_pct"`
	Volume             float64             `json:"volume"`
	ValueIDR           float64             `json:"value_idr"`
	MedianValue20D     float64             `json:"median_value_20d"`
	Frequency          *float64            `json:"frequency"`
	ForeignBuy         *float64            `json:"foreign_buy"`
	ForeignSell        *float64            `json:"foreign_sell"`
	ForeignNet         *float64            `json:"foreign_net"`
	ForeignAvailable   bool                `json:"foreign_available"`
	FrequencyAvailable bool                `json:"frequency_available"`
	IsSuspended        bool                `json:"is_suspended"`
	InLiquidUniverse   bool                `json:"in_liquid_universe"`
	Features           map[string]*float64 `json:"features"`
	FeatureVector      []*float64          `json:"feature_vector"`
}

type StockHistory struct {
	Symbol   string     `json:"symbol"`
	AsOfDate string     `json:"as_of_date"`
	Bars     []StockBar `json:"bars"`
}

type StockBar struct {
	Date               string   `json:"date"`
	Open               float64  `json:"open"`
	High               float64  `json:"high"`
	Low                float64  `json:"low"`
	Close              float64  `json:"close"`
	AdjClose           float64  `json:"adj_close"`
	Volume             float64  `json:"volume"`
	ValueIDR           float64  `json:"value_idr"`
	Frequency          *float64 `json:"frequency"`
	ForeignBuy         *float64 `json:"foreign_buy"`
	ForeignSell        *float64 `json:"foreign_sell"`
	ForeignNet         *float64 `json:"foreign_net"`
	ForeignAvailable   bool     `json:"foreign_available"`
	FrequencyAvailable bool     `json:"frequency_available"`
	IsSuspended        bool     `json:"is_suspended"`
	InLiquidUniverse   bool     `json:"in_liquid_universe"`
	MedianValue20D     float64  `json:"median_value_20d"`
}

type ModelLeaderboard struct {
	UpdatedAt           string         `json:"updated_at"`
	BacktestAssumptions map[string]any `json:"backtest_assumptions"`
	Experiments         []any          `json:"experiments"`
}

type PipelineSource struct {
	Name        string `json:"name"`
	Status      string `json:"status"`
	LastChecked string `json:"last_checked"`
	Detail      string `json:"detail"`
}

type PipelineStatus struct {
	GeneratedAt           string           `json:"generated_at"`
	LastStep              string           `json:"last_step"`
	AsOfDate              string           `json:"as_of_date"`
	DateMin               string           `json:"date_min"`
	DateMax               string           `json:"date_max"`
	TotalSymbols          int              `json:"total_symbols"`
	LiquidSymbols         int              `json:"liquid_symbols"`
	TotalRows             int              `json:"total_rows"`
	LiquidRows            int              `json:"liquid_rows"`
	MinMedianValueIDR     float64          `json:"min_median_value_idr"`
	LiquidityWindowDays   int              `json:"liquidity_window_days"`
	ForeignAvailablePct   float64          `json:"foreign_available_pct"`
	FrequencyAvailablePct float64          `json:"frequency_available_pct"`
	Sources               []PipelineSource `json:"sources"`
	Warnings              []string         `json:"warnings"`
}

type Loader struct {
	exportDir string

	mu          sync.RWMutex
	loaded      bool
	snapshot    *FeatureSnapshot
	bySymbol    map[string]SnapshotRow
	leaderboard *ModelLeaderboard
	status      *PipelineStatus
	stockCache  map[string]*StockHistory
	loadError   string
}

func NewLoader(exportDir string) *Loader {
	return &Loader{
		exportDir:  filepath.Clean(exportDir),
		bySymbol:   make(map[string]SnapshotRow),
		stockCache: make(map[string]*StockHistory),
	}
}

func (l *Loader) ExportDir() string {
	return l.exportDir
}

// Reload reads exported JSON files from EXPORT_DIR without restarting the server.
// Missing optional files are handled gracefully; errors are captured honestly.
func (l *Loader) Reload() error {
	var snap *FeatureSnapshot
	var bySym map[string]SnapshotRow
	var errs []string

	snapPath := filepath.Join(l.exportDir, "feature_snapshot.json")
	if b, err := os.ReadFile(snapPath); err == nil {
		var parsed FeatureSnapshot
		if err := json.Unmarshal(b, &parsed); err != nil {
			errs = append(errs, fmt.Sprintf("parse feature_snapshot.json: %v", err))
		} else {
			if parsed.AvailableDates == nil {
				parsed.AvailableDates = []string{}
			}
			if parsed.AsOfDate != "" && len(parsed.AvailableDates) == 0 {
				parsed.AvailableDates = []string{parsed.AsOfDate}
			}
			bySym = make(map[string]SnapshotRow, len(parsed.Rows))
			for i := range parsed.Rows {
				parsed.Rows[i].Symbol = strings.ToUpper(strings.TrimSpace(parsed.Rows[i].Symbol))
				bySym[parsed.Rows[i].Symbol] = parsed.Rows[i]
			}
			snap = &parsed
		}
	} else if !errors.Is(err, os.ErrNotExist) {
		errs = append(errs, fmt.Sprintf("read feature_snapshot.json: %v", err))
	} else {
		errs = append(errs, "feature_snapshot.json not found")
	}

	var lb *ModelLeaderboard
	lbPath := filepath.Join(l.exportDir, "model_leaderboard.json")
	if b, err := os.ReadFile(lbPath); err == nil {
		var parsed ModelLeaderboard
		if err := json.Unmarshal(b, &parsed); err != nil {
			errs = append(errs, fmt.Sprintf("parse model_leaderboard.json: %v", err))
		} else {
			if parsed.Experiments == nil {
				parsed.Experiments = []any{}
			}
			if parsed.BacktestAssumptions == nil {
				parsed.BacktestAssumptions = map[string]any{}
			}
			lb = &parsed
		}
	}

	var st *PipelineStatus
	stPath := filepath.Join(l.exportDir, "pipeline_status.json")
	if b, err := os.ReadFile(stPath); err == nil {
		var parsed PipelineStatus
		if err := json.Unmarshal(b, &parsed); err != nil {
			errs = append(errs, fmt.Sprintf("parse pipeline_status.json: %v", err))
		} else {
			if parsed.Sources == nil {
				parsed.Sources = []PipelineSource{}
			}
			if parsed.Warnings == nil {
				parsed.Warnings = []string{}
			}
			st = &parsed
		}
	}

	l.mu.Lock()
	defer l.mu.Unlock()

	if snap != nil {
		l.snapshot = snap
		l.bySymbol = bySym
		l.loaded = true
	} else {
		l.snapshot = nil
		l.bySymbol = make(map[string]SnapshotRow)
		l.loaded = false
	}
	l.leaderboard = lb
	l.status = st
	// Invalidate cached per-stock histories whenever the snapshot reloads.
	l.stockCache = make(map[string]*StockHistory)
	l.loadError = strings.Join(errs, "; ")

	if len(errs) > 0 && snap == nil {
		return errors.New(l.loadError)
	}
	return nil
}

func (l *Loader) IsLoaded() bool {
	l.mu.RLock()
	defer l.mu.RUnlock()
	return l.loaded
}

func (l *Loader) LoadError() string {
	l.mu.RLock()
	defer l.mu.RUnlock()
	return l.loadError
}

func (l *Loader) Snapshot() *FeatureSnapshot {
	l.mu.RLock()
	defer l.mu.RUnlock()
	return l.snapshot
}

func (l *Loader) RowBySymbol(sym string) (SnapshotRow, bool) {
	s, err := ValidateSymbol(sym)
	if err != nil {
		return SnapshotRow{}, false
	}
	l.mu.RLock()
	defer l.mu.RUnlock()
	row, ok := l.bySymbol[s]
	return row, ok
}

func (l *Loader) Leaderboard() *ModelLeaderboard {
	l.mu.RLock()
	defer l.mu.RUnlock()
	return l.leaderboard
}

func (l *Loader) PipelineStatus() *PipelineStatus {
	l.mu.RLock()
	defer l.mu.RUnlock()
	return l.status
}

// StockHistory lazily reads data/export/stocks/{SYMBOL}.json with strict symbol
// validation and absolute path containment to prevent path traversal.
func (l *Loader) StockHistory(sym string, days int) (*StockHistory, error) {
	cleanSym, err := ValidateSymbol(sym)
	if err != nil {
		return nil, err
	}

	l.mu.RLock()
	cached, ok := l.stockCache[cleanSym]
	l.mu.RUnlock()

	if !ok {
		stocksDir := filepath.Join(l.exportDir, "stocks")
		absDir, err := filepath.Abs(stocksDir)
		if err != nil {
			return nil, err
		}
		target := filepath.Join(absDir, cleanSym+".json")
		absTarget, err := filepath.Abs(target)
		if err != nil {
			return nil, err
		}
		if filepath.Dir(absTarget) != absDir {
			return nil, ErrInvalidSymbol
		}
		raw, err := os.ReadFile(absTarget)
		if err != nil {
			if errors.Is(err, os.ErrNotExist) {
				return nil, ErrNotFound
			}
			return nil, err
		}
		var parsed StockHistory
		if err := json.Unmarshal(raw, &parsed); err != nil {
			return nil, fmt.Errorf("parse stock history %s: %w", cleanSym, err)
		}
		parsed.Symbol = cleanSym
		if parsed.Bars == nil {
			parsed.Bars = []StockBar{}
		}
		sort.Slice(parsed.Bars, func(i, j int) bool {
			return parsed.Bars[i].Date < parsed.Bars[j].Date
		})
		l.mu.Lock()
		l.stockCache[cleanSym] = &parsed
		l.mu.Unlock()
		cached = &parsed
	}

	bars := cached.Bars
	if days > 0 && len(bars) > days {
		bars = bars[len(bars)-days:]
	}
	copied := make([]StockBar, len(bars))
	copy(copied, bars)
	return &StockHistory{
		Symbol:   cached.Symbol,
		AsOfDate: cached.AsOfDate,
		Bars:     copied,
	}, nil
}
