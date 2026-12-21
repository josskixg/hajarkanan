package api

import (
	"net/http"
	"sort"
	"strconv"
	"strings"

	"hajarkanan/backend/internal/db"
)

type screenerItem struct {
	Symbol             string             `json:"symbol"`
	Date               string             `json:"date"`
	Open               float64            `json:"open"`
	High               float64            `json:"high"`
	Low                float64            `json:"low"`
	Close              float64            `json:"close"`
	ChangePct          float64            `json:"change_pct"`
	Volume             float64            `json:"volume"`
	ValueIDR           float64            `json:"value_idr"`
	MedianValue20D     float64            `json:"median_value_20d"`
	Frequency          *float64           `json:"frequency"`
	ForeignNet         *float64           `json:"foreign_net"`
	ForeignAvailable   bool               `json:"foreign_available"`
	FrequencyAvailable bool               `json:"frequency_available"`
	IsSuspended        bool               `json:"is_suspended"`
	InLiquidUniverse   bool               `json:"in_liquid_universe"`
	Watched            bool               `json:"watched"`
	ScoreComposite     *float64           `json:"score_composite"`
	SignalLabel        string             `json:"signal_label"`
	AnomalyFlag        bool               `json:"anomaly_flag"`
	ModelScores        map[string]float64 `json:"model_scores"`
}

func (s *Server) handleScreener(w http.ResponseWriter, r *http.Request) {
	u := userFromContext(r)
	snap := s.loader.Snapshot()
	eng := s.engine.Status()

	q := strings.ToUpper(strings.TrimSpace(r.URL.Query().Get("q")))
	minValue := parseFloatQuery(r.URL.Query().Get("min_value"), 0)
	sortBy := strings.ToLower(strings.TrimSpace(r.URL.Query().Get("sort")))
	dir := strings.ToLower(strings.TrimSpace(r.URL.Query().Get("dir")))
	if dir != "asc" {
		dir = "desc"
	}
	limit := parseIntQuery(r.URL.Query().Get("limit"), 100)
	if limit < 1 {
		limit = 100
	}
	if limit > 500 {
		limit = 500
	}
	offset := parseIntQuery(r.URL.Query().Get("offset"), 0)
	if offset < 0 {
		offset = 0
	}
	onlyLiquid := parseBoolQuery(r.URL.Query().Get("only_liquid"), false)
	onlyWatched := parseBoolQuery(r.URL.Query().Get("only_watched"), false)
	requestedDate := strings.TrimSpace(r.URL.Query().Get("date"))

	watchedMap, _ := s.store.WatchlistSymbols(r.Context(), u.ID)
	scoreDates, _ := s.store.ListScoreDates(r.Context())

	availDatesSet := make(map[string]bool)
	availDates := make([]string, 0)
	addDate := func(d string) {
		if d != "" && !availDatesSet[d] {
			availDatesSet[d] = true
			availDates = append(availDates, d)
		}
	}
	if snap != nil {
		addDate(snap.AsOfDate)
		for _, d := range snap.AvailableDates {
			addDate(d)
		}
	}
	for _, d := range scoreDates {
		addDate(d)
	}
	sort.Sort(sort.Reverse(sort.StringSlice(availDates)))

	asOfDate := ""
	if snap != nil {
		asOfDate = snap.AsOfDate
	}
	if requestedDate != "" {
		asOfDate = requestedDate
	}

	scores := map[string]db.DailyScore{}
	if asOfDate != "" {
		if loaded, err := s.store.ListDailyScoresByDate(r.Context(), asOfDate); err == nil {
			scores = loaded
		}
	}

	items := make([]screenerItem, 0)
	if snap != nil && (requestedDate == "" || requestedDate == snap.AsOfDate) {
		for _, row := range snap.Rows {
			if asOfDate != "" && row.Date != "" && row.Date != asOfDate {
				continue
			}
			if q != "" && !strings.Contains(row.Symbol, q) {
				continue
			}
			if onlyLiquid && !row.InLiquidUniverse {
				continue
			}
			if onlyWatched && !watchedMap[row.Symbol] {
				continue
			}
			if minValue > 0 && row.MedianValue20D < minValue && row.ValueIDR < minValue {
				continue
			}
			it := screenerItem{
				Symbol:             row.Symbol,
				Date:               row.Date,
				Open:               row.Open,
				High:               row.High,
				Low:                row.Low,
				Close:              row.Close,
				ChangePct:          row.ChangePct,
				Volume:             row.Volume,
				ValueIDR:           row.ValueIDR,
				MedianValue20D:     row.MedianValue20D,
				Frequency:          row.Frequency,
				ForeignNet:         row.ForeignNet,
				ForeignAvailable:   row.ForeignAvailable,
				FrequencyAvailable: row.FrequencyAvailable,
				IsSuspended:        row.IsSuspended,
				InLiquidUniverse:   row.InLiquidUniverse,
				Watched:            watchedMap[row.Symbol],
				SignalLabel:        "unscored",
				ModelScores:        map[string]float64{},
			}
			if sc, ok := scores[row.Symbol]; ok {
				v := sc.ScoreComposite
				it.ScoreComposite = &v
				it.SignalLabel = sc.SignalLabel
				it.AnomalyFlag = sc.AnomalyFlag
				it.ModelScores = sc.Scores
			}
			items = append(items, it)
		}
	} else if len(scores) > 0 {
		for sym, sc := range scores {
			if q != "" && !strings.Contains(sym, q) {
				continue
			}
			if onlyLiquid && !sc.InLiquidUniverse {
				continue
			}
			if onlyWatched && !watchedMap[sym] {
				continue
			}
			if minValue > 0 && sc.ValueIDR < minValue {
				continue
			}
			v := sc.ScoreComposite
			items = append(items, screenerItem{
				Symbol:           sym,
				Date:             sc.AsOfDate,
				Close:            sc.ClosePrice,
				ChangePct:        sc.ChangePct,
				ValueIDR:         sc.ValueIDR,
				InLiquidUniverse: sc.InLiquidUniverse,
				Watched:          watchedMap[sym],
				ScoreComposite:   &v,
				SignalLabel:      sc.SignalLabel,
				AnomalyFlag:      sc.AnomalyFlag,
				ModelScores:      sc.Scores,
			})
		}
	}

	sortScreenerItems(items, sortBy, dir)

	total := len(items)
	if offset > total {
		offset = total
	}
	end := offset + limit
	if end > total {
		end = total
	}

	modelIDs := s.engine.ReadyModelIDs()
	if modelIDs == nil {
		modelIDs = []string{}
	}
	activeModels := make([]any, 0, len(eng.Models))
	for _, m := range eng.Models {
		activeModels = append(activeModels, m)
	}

	writeJSON(w, http.StatusOK, map[string]any{
		"as_of_date":      asOfDate,
		"total":           total,
		"items":           items[offset:end],
		"available_dates": availDates,
		"model_ids":       modelIDs,
		"active_models":   activeModels,
	})
}

func sortScreenerItems(items []screenerItem, sortBy, dir string) {
	if sortBy == "" {
		sortBy = "score_composite"
	}
	sort.Slice(items, func(i, j int) bool {
		a, b := items[i], items[j]
		var cmp int
		switch sortBy {
		case "symbol":
			cmp = strings.Compare(a.Symbol, b.Symbol)
		case "close":
			cmp = cmpFloat(a.Close, b.Close)
		case "change_pct":
			cmp = cmpFloat(a.ChangePct, b.ChangePct)
		case "value_idr", "value":
			cmp = cmpFloat(a.ValueIDR, b.ValueIDR)
		case "median_value_20d":
			cmp = cmpFloat(a.MedianValue20D, b.MedianValue20D)
		case "volume":
			cmp = cmpFloat(a.Volume, b.Volume)
		case "foreign_net":
			cmp = cmpOptFloat(a.ForeignNet, b.ForeignNet)
		case "frequency":
			cmp = cmpOptFloat(a.Frequency, b.Frequency)
		case "score_composite", "score":
			cmp = cmpOptFloat(a.ScoreComposite, b.ScoreComposite)
		default:
			if vA, okA := a.ModelScores[sortBy]; okA {
				if vB, okB := b.ModelScores[sortBy]; okB {
					cmp = cmpFloat(vA, vB)
				} else {
					cmp = 1
				}
			} else if _, okB := b.ModelScores[sortBy]; okB {
				cmp = -1
			} else {
				cmp = cmpOptFloat(a.ScoreComposite, b.ScoreComposite)
			}
		}
		if cmp == 0 {
			cmp = cmpFloat(a.ValueIDR, b.ValueIDR)
			if cmp == 0 {
				return a.Symbol < b.Symbol
			}
			return cmp > 0
		}
		if dir == "asc" {
			return cmp < 0
		}
		return cmp > 0
	})
}

func parseIntQuery(raw string, fallback int) int {
	v := strings.TrimSpace(raw)
	if v == "" {
		return fallback
	}
	n, err := strconv.Atoi(v)
	if err != nil {
		return fallback
	}
	return n
}

func parseFloatQuery(raw string, fallback float64) float64 {
	v := strings.TrimSpace(raw)
	if v == "" {
		return fallback
	}
	n, err := strconv.ParseFloat(v, 64)
	if err != nil {
		return fallback
	}
	return n
}

func parseBoolQuery(raw string, fallback bool) bool {
	switch strings.ToLower(strings.TrimSpace(raw)) {
	case "1", "true", "yes", "on":
		return true
	case "0", "false", "no", "off":
		return false
	default:
		return fallback
	}
}

func cmpFloat(a, b float64) int {
	switch {
	case a < b:
		return -1
	case a > b:
		return 1
	default:
		return 0
	}
}

func cmpOptFloat(a, b *float64) int {
	switch {
	case a == nil && b == nil:
		return 0
	case a == nil:
		return -1
	case b == nil:
		return 1
	default:
		return cmpFloat(*a, *b)
	}
}
