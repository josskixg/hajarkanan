package inference

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"hajarkanan/backend/internal/db"
)

type loadedModel struct {
	meta    ManifestModel
	session onnxSession
	status  ModelStatus
}

// Engine manages in-process ONNX Runtime model sessions and golden parity checks.
//
// Composite scoring formula (documented for transparency):
//   - For each ready model with output_kind != "anomaly_score":
//     - probability_pos outputs are already in [0, 1].
//     - raw_scalar outputs are min-max normalized across the snapshot rows into [0, 1].
//     - If score_direction == "lower_better", the normalized score is inverted (1 - v).
//   - score_composite is the arithmetic mean of normalized non-anomaly model scores,
//     clamped to [0, 1].
//   - anomaly_flag is set true if any anomaly_score model returns >= 0.70 (or for
//     raw anomaly scores outside [0, 1], in the top 5% highest risk tail).
type Engine struct {
	modelsDir string
	libConfig string
	backend   runtimeBackend
	store     *db.DB

	mu       sync.RWMutex
	models   []*loadedModel
	status   EngineStatus
	manifest *ActiveManifest
}

func NewEngine(modelsDir, onnxRuntimeLib string, store *db.DB) *Engine {
	cleanDir := filepath.Clean(modelsDir)
	return &Engine{
		modelsDir: cleanDir,
		libConfig: strings.TrimSpace(onnxRuntimeLib),
		backend:   newRuntimeBackend(),
		store:     store,
		status: EngineStatus{
			Status:       "unavailable",
			Detail:       "not yet loaded",
			ManifestPath: filepath.Join(cleanDir, "active_manifest.json"),
			Models:       []ModelStatus{},
		},
	}
}

// Reload loads active_manifest.json, initializes ONNX Runtime (once per process),
// opens model sessions, and verifies golden parity vectors.
// It never panics on missing libs, ABI mismatches, or missing model files.
func (e *Engine) Reload(ctx context.Context) EngineStatus {
	manifestPath := filepath.Join(e.modelsDir, "active_manifest.json")
	nextStatus := EngineStatus{
		Status:       "unavailable",
		ManifestPath: manifestPath,
		Models:       []ModelStatus{},
	}

	raw, err := os.ReadFile(manifestPath)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			nextStatus.Status = "unavailable"
			nextStatus.Detail = "active_manifest.json not found in " + e.modelsDir
		} else {
			nextStatus.Status = "error"
			nextStatus.Detail = fmt.Sprintf("read active_manifest.json: %v", err)
		}
		e.swapModels(nil, nil, nextStatus)
		return nextStatus
	}

	var manifest ActiveManifest
	if err := json.Unmarshal(raw, &manifest); err != nil {
		nextStatus.Status = "error"
		nextStatus.Detail = fmt.Sprintf("parse active_manifest.json: %v", err)
		e.swapModels(nil, nil, nextStatus)
		return nextStatus
	}
	nextStatus.UpdatedAt = manifest.UpdatedAt

	if len(manifest.Models) == 0 {
		nextStatus.Status = "unavailable"
		nextStatus.Detail = "active_manifest.json contains 0 models"
		e.swapModels(nil, &manifest, nextStatus)
		return nextStatus
	}

	libPath, ortVer, initErr := e.backend.Init(e.libConfig)
	if initErr != nil {
		nextStatus.Status = "unavailable"
		nextStatus.Detail = fmt.Sprintf("ONNX Runtime init failed: %v", initErr)
		for _, m := range manifest.Models {
			ms := ModelStatus{
				ID:             m.ID,
				Name:           m.Name,
				Target:         m.Target,
				TaskType:       m.TaskType,
				Algorithm:      m.Algorithm,
				Version:        m.Version,
				OutputKind:     m.OutputKind,
				ScoreDirection: m.ScoreDirection,
				Status:         "unavailable",
				Detail:         initErr.Error(),
				Metrics:        m.Metrics,
			}
			nextStatus.Models = append(nextStatus.Models, ms)
			e.recordRun(ctx, ms)
		}
		e.swapModels(nil, &manifest, nextStatus)
		return nextStatus
	}
	nextStatus.LibraryPath = libPath
	nextStatus.ORTVersion = ortVer

	loaded := make([]*loadedModel, 0, len(manifest.Models))
	readyCount := 0
	errorCount := 0
	parityFailCount := 0

	for _, meta := range manifest.Models {
		if len(meta.FeatureNames) == 0 {
			meta.FeatureNames = manifest.FeatureNames
		}
		ms := ModelStatus{
			ID:             meta.ID,
			Name:           meta.Name,
			Target:         meta.Target,
			TaskType:       meta.TaskType,
			Algorithm:      meta.Algorithm,
			Version:        meta.Version,
			OutputKind:     meta.OutputKind,
			ScoreDirection: meta.ScoreDirection,
			Status:         "error",
			Metrics:        meta.Metrics,
		}

		onnxPath, err := safeJoin(e.modelsDir, meta.ONNXFile)
		if err != nil {
			ms.Detail = fmt.Sprintf("invalid onnx_file %q: %v", meta.ONNXFile, err)
			nextStatus.Models = append(nextStatus.Models, ms)
			errorCount++
			e.recordRun(ctx, ms)
			continue
		}
		if _, err := os.Stat(onnxPath); err != nil {
			ms.Detail = fmt.Sprintf("onnx file missing: %s", meta.ONNXFile)
			nextStatus.Models = append(nextStatus.Models, ms)
			errorCount++
			e.recordRun(ctx, ms)
			continue
		}

		sess, err := e.backend.OpenSession(onnxPath, meta.InputName, meta.OutputName)
		if err != nil {
			ms.Detail = err.Error()
			nextStatus.Models = append(nextStatus.Models, ms)
			errorCount++
			e.recordRun(ctx, ms)
			continue
		}

		ms.Status = "ready"
		if meta.GoldenFile != "" {
			if err := e.verifyGolden(sess, meta, &ms); err != nil {
				ms.ParityChecked = true
				ms.ParityOK = false
				ms.Detail = fmt.Sprintf("golden check error: %v", err)
				parityFailCount++
			} else if ms.ParityChecked && !ms.ParityOK {
				parityFailCount++
			}
		}

		loaded = append(loaded, &loadedModel{meta: meta, session: sess, status: ms})
		nextStatus.Models = append(nextStatus.Models, ms)
		readyCount++
		e.recordRun(ctx, ms)
	}

	switch {
	case readyCount == 0:
		nextStatus.Status = "error"
		nextStatus.Detail = fmt.Sprintf("0/%d models loaded cleanly", len(manifest.Models))
	case errorCount > 0 || parityFailCount > 0:
		nextStatus.Status = "ready"
		nextStatus.Detail = fmt.Sprintf("%d/%d models ready (%d load errors, %d golden parity warnings)", readyCount, len(manifest.Models), errorCount, parityFailCount)
	default:
		nextStatus.Status = "ready"
		nextStatus.Detail = fmt.Sprintf("%d/%d models ready and verified", readyCount, len(manifest.Models))
	}

	e.swapModels(loaded, &manifest, nextStatus)
	return nextStatus
}

func (e *Engine) verifyGolden(sess onnxSession, meta ManifestModel, ms *ModelStatus) error {
	goldenPath, err := safeJoin(e.modelsDir, meta.GoldenFile)
	if err != nil {
		return err
	}
	raw, err := os.ReadFile(goldenPath)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return nil
		}
		return err
	}
	var gf GoldenFile
	if err := json.Unmarshal(raw, &gf); err != nil {
		return err
	}
	if len(gf.Samples) == 0 {
		return nil
	}
	tol := gf.Tolerance
	if tol <= 0 {
		tol = 1e-4
	}
	cols := len(meta.FeatureNames)
	if len(gf.FeatureNames) > 0 {
		cols = len(gf.FeatureNames)
	}
	if cols == 0 {
		cols = len(gf.Samples[0].Input)
	}
	rows := len(gf.Samples)
	buf := make([]float32, rows*cols)
	for r, s := range gf.Samples {
		for c := 0; c < cols; c++ {
			var v float64
			if c < len(s.Input) {
				v = s.Input[c]
			}
			if math.IsNaN(v) || math.IsInf(v, 0) {
				v = imputeAt(meta.ImputeValues, c)
			}
			buf[r*cols+c] = float32(v)
		}
	}
	preds, err := sess.RunBatch(buf, int64(rows), int64(cols), meta.OutputKind, meta.OutputIndex)
	if err != nil {
		return err
	}
	maxDiff := 0.0
	for i, s := range gf.Samples {
		diff := math.Abs(preds[i] - s.ExpectedOutput)
		if diff > maxDiff {
			maxDiff = diff
		}
	}
	ms.ParityChecked = true
	ms.Tolerance = tol
	ms.MaxAbsDiff = &maxDiff
	ms.ParityOK = maxDiff <= tol
	if !ms.ParityOK {
		ms.Detail = fmt.Sprintf("golden parity mismatch: max_abs_diff=%.6g > tol=%.6g", maxDiff, tol)
	}
	return nil
}

func (e *Engine) Status() EngineStatus {
	e.mu.RLock()
	defer e.mu.RUnlock()
	cp := e.status
	cp.Models = make([]ModelStatus, len(e.status.Models))
	copy(cp.Models, e.status.Models)
	return cp
}

func (e *Engine) ReadyModelIDs() []string {
	e.mu.RLock()
	defer e.mu.RUnlock()
	ids := make([]string, 0, len(e.models))
	for _, m := range e.models {
		ids = append(ids, m.meta.ID)
	}
	return ids
}

func (e *Engine) Close() error {
	e.mu.Lock()
	old := e.models
	e.models = nil
	e.mu.Unlock()

	for _, m := range old {
		_ = m.session.Close()
	}
	return e.backend.Shutdown()
}

func (e *Engine) swapModels(next []*loadedModel, manifest *ActiveManifest, st EngineStatus) {
	e.mu.Lock()
	old := e.models
	e.models = next
	e.manifest = manifest
	if st.LastScoredAt == "" {
		st.LastScoredAt = e.status.LastScoredAt
		st.ScoredDate = e.status.ScoredDate
		st.ScoredCount = e.status.ScoredCount
	}
	e.status = st
	e.mu.Unlock()

	for _, m := range old {
		_ = m.session.Close()
	}
}

func (e *Engine) recordRun(ctx context.Context, ms ModelStatus) {
	if e.store == nil {
		return
	}
	_ = e.store.RecordModelRun(ctx, db.ModelRun{
		ModelID:    ms.ID,
		Version:    ms.Version,
		Status:     ms.Status,
		MaxAbsDiff: ms.MaxAbsDiff,
		ParityOK:   ms.ParityOK,
		Detail:     ms.Detail,
		LoadedAt:   time.Now().UTC(),
	})
}
