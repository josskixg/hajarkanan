package api

import (
	"net/http"

	"hajarkanan/backend/internal/snapshot"
)

func (s *Server) handleStockDetail(w http.ResponseWriter, r *http.Request) {
	u := userFromContext(r)
	sym, err := snapshot.ValidateSymbol(r.PathValue("symbol"))
	if err != nil {
		writeError(w, http.StatusBadRequest, "INVALID_SYMBOL", "Invalid stock symbol")
		return
	}
	days := parseIntQuery(r.URL.Query().Get("days"), 180)
	if days < 1 {
		days = 180
	}
	if days > 1500 {
		days = 1500
	}

	row, hasRow := s.loader.RowBySymbol(sym)
	hist, histErr := s.loader.StockHistory(sym, days)
	if !hasRow && histErr != nil {
		writeError(w, http.StatusNotFound, "SYMBOL_NOT_FOUND", "Stock symbol not found in snapshot")
		return
	}

	asOfDate := ""
	if hasRow {
		asOfDate = row.Date
	}
	bars := []snapshot.StockBar{}
	if hist != nil {
		bars = hist.Bars
		if asOfDate == "" {
			asOfDate = hist.AsOfDate
		}
	}

	var latest map[string]any
	if hasRow {
		latest = map[string]any{
			"symbol":              row.Symbol,
			"date":                row.Date,
			"open":                row.Open,
			"high":                row.High,
			"low":                 row.Low,
			"close":               row.Close,
			"adj_close":           row.AdjClose,
			"change_pct":          row.ChangePct,
			"volume":              row.Volume,
			"value_idr":           row.ValueIDR,
			"median_value_20d":    row.MedianValue20D,
			"frequency":           row.Frequency,
			"foreign_buy":         row.ForeignBuy,
			"foreign_sell":        row.ForeignSell,
			"foreign_net":         row.ForeignNet,
			"foreign_available":   row.ForeignAvailable,
			"frequency_available": row.FrequencyAvailable,
			"is_suspended":        row.IsSuspended,
			"in_liquid_universe":  row.InLiquidUniverse,
			"score_composite":     nil,
			"signal_label":        "unscored",
			"anomaly_flag":        false,
			"model_scores":        map[string]float64{},
		}
		if snap := s.loader.Snapshot(); snap != nil && snap.AsOfDate != "" {
			asOfDate = snap.AsOfDate
		}
		if scores, err := s.store.ListDailyScoresByDate(r.Context(), asOfDate); err == nil {
			if sc, ok := scores[sym]; ok {
				latest["score_composite"] = sc.ScoreComposite
				latest["signal_label"] = sc.SignalLabel
				latest["anomaly_flag"] = sc.AnomalyFlag
				latest["model_scores"] = sc.Scores
			}
		}
	}

	watchedMap, _ := s.store.WatchlistSymbols(r.Context(), u.ID)
	writeJSON(w, http.StatusOK, map[string]any{
		"symbol":     sym,
		"as_of_date": asOfDate,
		"latest":     latest,
		"bars":       bars,
		"watched":    watchedMap[sym],
	})
}

func (s *Server) handleLeaderboard(w http.ResponseWriter, r *http.Request) {
	lb := s.loader.Leaderboard()
	eng := s.engine.Status()

	updatedAt := ""
	assumptions := map[string]any{}
	experiments := []any{}
	if lb != nil {
		updatedAt = lb.UpdatedAt
		assumptions = lb.BacktestAssumptions
		experiments = lb.Experiments
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"updated_at":           updatedAt,
		"backtest_assumptions": assumptions,
		"active_models":        eng.Models,
		"experiments":          experiments,
	})
}

func (s *Server) handleStatus(w http.ResponseWriter, r *http.Request) {
	var schedStatus any = map[string]any{"enabled": false}
	if s.scheduler != nil {
		schedStatus = s.scheduler.Status()
	}
	var tgStatus any = map[string]any{"enabled": false, "running": false}
	if s.bot != nil {
		tgStatus = s.bot.Status()
	}
	latestJob, err := s.store.GetLatestPipelineJob(r.Context())
	if err != nil {
		latestJob = nil
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"pipeline":   s.loader.PipelineStatus(),
		"latest_job": latestJob,
		"onnx":       s.engine.Status(),
		"scheduler":  schedStatus,
		"telegram":   tgStatus,
	})
}
