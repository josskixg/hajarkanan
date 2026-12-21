package inference

import (
	"context"
	"math"
	"os"
	"path/filepath"
	"testing"

	"hajarkanan/backend/internal/snapshot"
)

type fakeBackend struct {
	initErr error
	preds   []float64
}

func (f *fakeBackend) Init(_ string) (string, string, error) {
	if f.initErr != nil {
		return "", "", f.initErr
	}
	return "fake.dll", "1.0.0", nil
}

func (f *fakeBackend) OpenSession(_, _, _ string) (onnxSession, error) {
	return &fakeSession{preds: f.preds}, nil
}

func (f *fakeBackend) Shutdown() error { return nil }

type fakeSession struct {
	preds []float64
}

func (s *fakeSession) RunBatch(_ []float32, rows, _ int64, _ string, _ int) ([]float64, error) {
	out := make([]float64, rows)
	for i := int64(0); i < rows; i++ {
		if int(i) < len(s.preds) {
			out[i] = s.preds[i]
		}
	}
	return out, nil
}

func (s *fakeSession) Close() error { return nil }

func TestEngineMissingManifestIsGraceful(t *testing.T) {
	eng := NewEngine(t.TempDir(), "", nil)
	st := eng.Reload(context.Background())
	if st.Status != "unavailable" {
		t.Fatalf("expected unavailable, got %q", st.Status)
	}
}

func TestEngineGoldenParityAndScoring(t *testing.T) {
	dir := t.TempDir()
	// Create dummy ONNX placeholder file (backend is mocked).
	if err := os.WriteFile(filepath.Join(dir, "m1.onnx"), []byte("dummy"), 0o644); err != nil {
		t.Fatal(err)
	}
	manifest := `{
		"schema_version": 1,
		"feature_names": ["f1", "f2"],
		"models": [{
			"id": "m1", "name": "M1", "target": "t", "task_type": "classification",
			"onnx_file": "m1.onnx", "golden_file": "m1.golden.json",
			"feature_names": ["f1", "f2"], "output_kind": "probability_pos",
			"output_index": 1, "score_direction": "higher_better",
			"impute_values": [0.5, -0.5]
		}]
	}`
	if err := os.WriteFile(filepath.Join(dir, "active_manifest.json"), []byte(manifest), 0o644); err != nil {
		t.Fatal(err)
	}
	golden := `{
		"model_id": "m1",
		"feature_names": ["f1", "f2"],
		"samples": [{"input": [0.1, 0.2], "expected_output": 0.72}],
		"tolerance": 0.001
	}`
	if err := os.WriteFile(filepath.Join(dir, "m1.golden.json"), []byte(golden), 0o644); err != nil {
		t.Fatal(err)
	}

	eng := NewEngine(dir, "", nil)
	eng.backend = &fakeBackend{preds: []float64{0.72, 0.30}}
	st := eng.Reload(context.Background())
	if st.Status != "ready" || len(st.Models) != 1 || !st.Models[0].ParityOK {
		t.Fatalf("unexpected engine status: %+v", st)
	}

	f1 := 0.2
	snap := &snapshot.FeatureSnapshot{
		AsOfDate:     "2026-12-18",
		FeatureNames: []string{"f1", "f2"},
		Rows: []snapshot.SnapshotRow{
			{Symbol: "BBCA", Date: "2026-12-18", Features: map[string]*float64{"f1": &f1, "f2": nil}},
			{Symbol: "BBRI", Date: "2026-12-18", Features: map[string]*float64{"f1": &f1, "f2": nil}},
		},
	}
	scores, err := eng.ScoreSnapshot(context.Background(), snap)
	if err != nil {
		t.Fatalf("ScoreSnapshot: %v", err)
	}
	if scores["BBCA"].SignalLabel != "strong_buy" {
		t.Fatalf("expected BBCA strong_buy, got %s", scores["BBCA"].SignalLabel)
	}
	if scores["BBRI"].SignalLabel != "watch_risk" {
		t.Fatalf("expected BBRI watch_risk, got %s", scores["BBRI"].SignalLabel)
	}
}

func TestNormalizeScoresLowerBetter(t *testing.T) {
	norm := normalizeScores([]float64{0.2, 0.8}, "probability_pos", "lower_better")
	if math.Abs(norm[0]-0.8) > 1e-9 || math.Abs(norm[1]-0.2) > 1e-9 {
		t.Fatalf("unexpected inverted probs: %v", norm)
	}
}
