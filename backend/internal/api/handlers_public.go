package api

import (
	"context"
	"net/http"
	"sort"
	"time"

	"hajarkanan/backend/internal/db"
	"hajarkanan/backend/internal/scheduler"
	"hajarkanan/backend/internal/snapshot"
)

func (s *Server) handleHealth(w http.ResponseWriter, r *http.Request) {
	ctx, cancel := context.WithTimeout(r.Context(), 2*time.Second)
	defer cancel()

	dbOK := s.store.Ping(ctx) == nil
	engStatus := s.engine.Status()
	status := "ok"
	if !dbOK {
		status = "degraded"
	}

	writeJSON(w, http.StatusOK, map[string]any{
		"status":          status,
		"time_wib":        time.Now().In(scheduler.LocationWIB()).Format(time.RFC3339),
		"db_ok":           dbOK,
		"snapshot_loaded": s.loader.IsLoaded(),
		"onnx_status":     engStatus.Status,
		"onnx_detail":     engStatus.Detail,
	})
}

func (s *Server) handlePublicOverview(w http.ResponseWriter, r *http.Request) {
	ps := s.loader.PipelineStatus()
	snap := s.loader.Snapshot()
	eng := s.engine.Status()
	lb := s.loader.Leaderboard()

	asOfDate := ""
	totalSymbols := 0
	liquidSymbols := 0
	totalRows := 0
	foreignPct := 0.0
	freqPct := 0.0
	warnings := []string{}

	if ps != nil {
		asOfDate = ps.AsOfDate
		totalSymbols = ps.TotalSymbols
		liquidSymbols = ps.LiquidSymbols
		totalRows = ps.TotalRows
		foreignPct = ps.ForeignAvailablePct
		freqPct = ps.FrequencyAvailablePct
		warnings = ps.Warnings
	}
	if snap != nil {
		if asOfDate == "" {
			asOfDate = snap.AsOfDate
		}
		if totalSymbols == 0 {
			totalSymbols = len(snap.Rows)
		}
		if liquidSymbols == 0 {
			for _, row := range snap.Rows {
				if row.InLiquidUniverse {
					liquidSymbols++
				}
			}
		}
	}

	activeModels := 0
	for _, m := range eng.Models {
		if m.Status == "ready" {
			activeModels++
		}
	}

	sampleSignals := make([]map[string]any, 0)
	if snap != nil && len(snap.Rows) > 0 {
		targetDate := snap.AsOfDate
		if targetDate == "" {
			targetDate = asOfDate
		}
		scores, _ := s.store.ListDailyScoresByDate(r.Context(), targetDate)
		type entry struct {
			row   snapshot.SnapshotRow
			score *db.DailyScore
		}
		entries := make([]entry, 0, len(snap.Rows))
		for _, row := range snap.Rows {
			if targetDate != "" && row.Date != "" && row.Date != targetDate {
				continue
			}
			if !row.InLiquidUniverse {
				continue
			}
			var sp *db.DailyScore
			if sc, ok := scores[row.Symbol]; ok {
				cp := sc
				sp = &cp
			}
			entries = append(entries, entry{row: row, score: sp})
		}
		sort.Slice(entries, func(i, j int) bool {
			si, sj := -1.0, -1.0
			if entries[i].score != nil {
				si = entries[i].score.ScoreComposite
			}
			if entries[j].score != nil {
				sj = entries[j].score.ScoreComposite
			}
			if si != sj {
				return si > sj
			}
			return entries[i].row.ValueIDR > entries[j].row.ValueIDR
		})
		if len(entries) > 5 {
			entries = entries[:5]
		}
		for _, e := range entries {
			item := map[string]any{
				"symbol":     e.row.Symbol,
				"date":       e.row.Date,
				"close":      e.row.Close,
				"change_pct": e.row.ChangePct,
				"value_idr":  e.row.ValueIDR,
			}
			if e.score != nil {
				item["score_composite"] = e.score.ScoreComposite
				item["signal_label"] = e.score.SignalLabel
				item["anomaly_flag"] = e.score.AnomalyFlag
			} else {
				item["score_composite"] = nil
				item["signal_label"] = "unscored"
				item["anomaly_flag"] = false
			}
			sampleSignals = append(sampleSignals, item)
		}
	}

	var backtestSummary map[string]any
	if lb != nil && len(lb.Experiments) > 0 {
		backtestSummary = map[string]any{
			"updated_at":        lb.UpdatedAt,
			"experiments_count": len(lb.Experiments),
			"assumptions":       lb.BacktestAssumptions,
		}
	}

	writeJSON(w, http.StatusOK, map[string]any{
		"as_of_date":              asOfDate,
		"liquid_symbols_count":    liquidSymbols,
		"total_symbols_count":     totalSymbols,
		"total_rows":              totalRows,
		"foreign_available_pct":   foreignPct,
		"frequency_available_pct": freqPct,
		"active_models_count":     activeModels,
		"sample_top_signals":      sampleSignals,
		"onnx_status":             eng.Status,
		"data_warnings":           warnings,
		"backtest_summary":        backtestSummary,
	})
}
