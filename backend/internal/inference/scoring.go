package inference

import (
	"context"
	"errors"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"hajarkanan/backend/internal/db"
	"hajarkanan/backend/internal/snapshot"
)

// ScoreSnapshot executes all ready ONNX models over snap.Rows and writes daily scores to SQLite.
func (e *Engine) ScoreSnapshot(ctx context.Context, snap *snapshot.FeatureSnapshot) (map[string]RowScore, error) {
	if snap == nil || len(snap.Rows) == 0 {
		return map[string]RowScore{}, nil
	}

	e.mu.RLock()
	models := make([]*loadedModel, len(e.models))
	copy(models, e.models)
	e.mu.RUnlock()

	if len(models) == 0 {
		return map[string]RowScore{}, errors.New("no ready ONNX models loaded")
	}

	asOfDate := snap.AsOfDate
	targetRows := make([]snapshot.SnapshotRow, 0, len(snap.Rows))
	for _, row := range snap.Rows {
		if asOfDate != "" && row.Date != "" && row.Date != asOfDate {
			continue
		}
		targetRows = append(targetRows, row)
	}
	if len(targetRows) == 0 {
		targetRows = snap.Rows
	}

	rows := len(targetRows)
	snapFeatIdx := make(map[string]int, len(snap.FeatureNames))
	for i, name := range snap.FeatureNames {
		snapFeatIdx[name] = i
	}

	perModelRaw := make(map[string][]float64, len(models))
	perModelNorm := make(map[string][]float64, len(models))
	anomalyLowerIsAnomalous := make(map[string]bool)
	anomalyAlgorithms := make(map[string]string)
	var anomalyModelIDs []string
	var scoreModelIDs []string

	for _, lm := range models {
		meta := lm.meta
		cols := len(meta.FeatureNames)
		if cols == 0 {
			cols = len(snap.FeatureNames)
		}
		if cols == 0 {
			return nil, fmt.Errorf("model %s has no feature names", meta.ID)
		}
		buf := make([]float32, rows*cols)
		for r, row := range targetRows {
			for c := 0; c < cols; c++ {
				fname := ""
				if c < len(meta.FeatureNames) {
					fname = meta.FeatureNames[c]
				} else if c < len(snap.FeatureNames) {
					fname = snap.FeatureNames[c]
				}
				v := extractFeature(row, fname, snapFeatIdx, meta.ImputeValues, c)
				buf[r*cols+c] = float32(v)
			}
		}

		preds, err := lm.session.RunBatch(buf, int64(rows), int64(cols), meta.OutputKind, meta.OutputIndex)
		if err != nil {
			return nil, fmt.Errorf("inference model %s: %w", meta.ID, err)
		}
		perModelRaw[meta.ID] = preds

		if meta.OutputKind == "anomaly_score" {
			anomalyModelIDs = append(anomalyModelIDs, meta.ID)
			anomalyLowerIsAnomalous[meta.ID] = (meta.ScoreDirection == "lower_better")
			anomalyAlgorithms[meta.ID] = strings.ToLower(meta.Algorithm)
		} else {
			scoreModelIDs = append(scoreModelIDs, meta.ID)
			perModelNorm[meta.ID] = normalizeScores(preds, meta.OutputKind, meta.ScoreDirection)
		}
	}

	// Precompute anomaly thresholds respecting model decision boundary and score_direction.
	// sklearn IsolationForest decision_function flags samples strictly below 0.0 as anomalies.
	anomalyThresholds := make(map[string]float64, len(anomalyModelIDs))
	anomalyStrictBelow := make(map[string]bool, len(anomalyModelIDs))
	for _, id := range anomalyModelIDs {
		vals := perModelRaw[id]
		if anomalyAlgorithms[id] == "isolation_forest" && anomalyLowerIsAnomalous[id] {
			anomalyThresholds[id] = 0.0
			anomalyStrictBelow[id] = true
		} else if anomalyLowerIsAnomalous[id] {
			anomalyThresholds[id] = percentile(vals, 0.05)
		} else {
			anomalyThresholds[id] = percentile(vals, 0.95)
		}
	}

	now := time.Now().UTC()
	out := make(map[string]RowScore, rows)
	dbRows := make([]db.DailyScore, 0, rows)

	for i, row := range targetRows {
		scores := make(map[string]float64, len(models))
		for id, preds := range perModelRaw {
			scores[id] = round6(preds[i])
		}

		composite := 0.5
		if len(scoreModelIDs) > 0 {
			sum := 0.0
			for _, id := range scoreModelIDs {
				sum += perModelNorm[id][i]
			}
			composite = clamp01(sum / float64(len(scoreModelIDs)))
		}

		isAnomaly := false
		for _, id := range anomalyModelIDs {
			if anomalyStrictBelow[id] {
				if perModelRaw[id][i] < anomalyThresholds[id] {
					isAnomaly = true
					break
				}
			} else if anomalyLowerIsAnomalous[id] {
				if perModelRaw[id][i] <= anomalyThresholds[id] {
					isAnomaly = true
					break
				}
			} else {
				if perModelRaw[id][i] >= anomalyThresholds[id] {
					isAnomaly = true
					break
				}
			}
		}

		label := deriveSignalLabel(composite, isAnomaly)
		d := row.Date
		if d == "" {
			d = asOfDate
		}
		sym := strings.ToUpper(strings.TrimSpace(row.Symbol))
		rs := RowScore{
			Symbol:         sym,
			Date:           d,
			ScoreComposite: round6(composite),
			SignalLabel:    label,
			AnomalyFlag:    isAnomaly,
			Scores:         scores,
		}
		out[sym] = rs
		dbRows = append(dbRows, db.DailyScore{
			AsOfDate:         asOfDate,
			Symbol:           sym,
			ScoreComposite:   rs.ScoreComposite,
			SignalLabel:      rs.SignalLabel,
			AnomalyFlag:      rs.AnomalyFlag,
			Scores:           rs.Scores,
			ClosePrice:       row.Close,
			ValueIDR:         row.ValueIDR,
			ChangePct:        row.ChangePct,
			InLiquidUniverse: row.InLiquidUniverse,
			ComputedAt:       now,
		})
	}

	if e.store != nil && asOfDate != "" {
		if err := e.store.SaveDailyScores(ctx, dbRows); err != nil {
			return out, fmt.Errorf("persist scores_daily: %w", err)
		}
	}

	e.mu.Lock()
	e.status.LastScoredAt = now.Format(time.RFC3339)
	e.status.ScoredDate = asOfDate
	e.status.ScoredCount = len(out)
	e.mu.Unlock()

	return out, nil
}

func extractFeature(row snapshot.SnapshotRow, fname string, snapIdx map[string]int, impute []float64, col int) float64 {
	if row.Features != nil {
		if vp, ok := row.Features[fname]; ok && vp != nil && !math.IsNaN(*vp) && !math.IsInf(*vp, 0) {
			return *vp
		}
	}
	if idx, ok := snapIdx[fname]; ok && idx >= 0 && idx < len(row.FeatureVector) {
		if vp := row.FeatureVector[idx]; vp != nil && !math.IsNaN(*vp) && !math.IsInf(*vp, 0) {
			return *vp
		}
	}
	return imputeAt(impute, col)
}

func imputeAt(impute []float64, idx int) float64 {
	if idx >= 0 && idx < len(impute) && !math.IsNaN(impute[idx]) && !math.IsInf(impute[idx], 0) {
		return impute[idx]
	}
	return 0.0
}

func normalizeScores(preds []float64, outputKind, direction string) []float64 {
	out := make([]float64, len(preds))
	if len(preds) == 0 {
		return out
	}
	if outputKind == "probability_pos" {
		for i, v := range preds {
			n := clamp01(v)
			if direction == "lower_better" {
				n = 1 - n
			}
			out[i] = n
		}
		return out
	}
	minV, maxV := preds[0], preds[0]
	for _, v := range preds[1:] {
		if v < minV {
			minV = v
		}
		if v > maxV {
			maxV = v
		}
	}
	span := maxV - minV
	for i, v := range preds {
		n := 0.5
		if span > 1e-12 {
			n = clamp01((v - minV) / span)
		}
		if direction == "lower_better" {
			n = 1 - n
		}
		out[i] = n
	}
	return out
}

func deriveSignalLabel(composite float64, anomaly bool) string {
	if anomaly {
		return "anomaly"
	}
	switch {
	case composite >= 0.70:
		return "strong_buy"
	case composite >= 0.58:
		return "buy"
	case composite <= 0.35:
		return "watch_risk"
	default:
		return "neutral"
	}
}

func percentile(vals []float64, p float64) float64 {
	if len(vals) == 0 {
		return 0
	}
	cp := make([]float64, len(vals))
	copy(cp, vals)
	sort.Float64s(cp)
	idx := int(math.Floor(p * float64(len(cp)-1)))
	if idx < 0 {
		idx = 0
	}
	if idx >= len(cp) {
		idx = len(cp) - 1
	}
	return cp[idx]
}

func safeJoin(baseDir, rel string) (string, error) {
	if rel == "" {
		return "", errors.New("empty path")
	}
	if filepath.IsAbs(rel) {
		return "", errors.New("absolute paths are not allowed")
	}
	absBase, err := filepath.Abs(baseDir)
	if err != nil {
		return "", err
	}
	absTarget, err := filepath.Abs(filepath.Join(absBase, rel))
	if err != nil {
		return "", err
	}
	if absTarget != absBase && !strings.HasPrefix(absTarget, absBase+string(os.PathSeparator)) {
		return "", errors.New("path escapes models directory")
	}
	return absTarget, nil
}

func clamp01(v float64) float64 {
	if math.IsNaN(v) || v < 0 {
		return 0
	}
	if v > 1 {
		return 1
	}
	return v
}

func round6(v float64) float64 {
	return math.Round(v*1e6) / 1e6
}
