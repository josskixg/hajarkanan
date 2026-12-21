package inference

// ActiveManifest matches data/models/active_manifest.json in CONTRACTS.md.
type ActiveManifest struct {
	SchemaVersion int             `json:"schema_version"`
	UpdatedAt     string          `json:"updated_at"`
	FeatureNames  []string        `json:"feature_names"`
	Models        []ManifestModel `json:"models"`
}

type ManifestModel struct {
	ID             string             `json:"id"`
	Name           string             `json:"name"`
	Target         string             `json:"target"`
	TaskType       string             `json:"task_type"`
	Algorithm      string             `json:"algorithm"`
	Version        string             `json:"version"`
	TrainedAt      string             `json:"trained_at"`
	ONNXFile       string             `json:"onnx_file"`
	GoldenFile     string             `json:"golden_file"`
	Opset          int                `json:"opset"`
	FeatureNames   []string           `json:"feature_names"`
	InputName      string             `json:"input_name"`
	OutputName     string             `json:"output_name"`
	OutputKind     string             `json:"output_kind"` // probability_pos | raw_scalar | anomaly_score
	OutputIndex    int                `json:"output_index"`
	ScoreDirection string             `json:"score_direction"` // higher_better | lower_better
	ImputeValues   []float64          `json:"impute_values"`
	Metrics        map[string]float64 `json:"metrics"`
}

// GoldenFile matches data/models/{model_id}.golden.json in CONTRACTS.md.
type GoldenFile struct {
	ModelID        string         `json:"model_id"`
	FeatureNames   []string       `json:"feature_names"`
	Samples        []GoldenSample `json:"samples"`
	Tolerance      float64        `json:"tolerance"`
}

type GoldenSample struct {
	Input          []float64 `json:"input"`
	ExpectedOutput float64   `json:"expected_output"`
}

// ModelStatus exposes honest per-model load and parity verification state.
type ModelStatus struct {
	ID             string             `json:"id"`
	Name           string             `json:"name"`
	Target         string             `json:"target"`
	TaskType       string             `json:"task_type"`
	Algorithm      string             `json:"algorithm"`
	Version        string             `json:"version"`
	OutputKind     string             `json:"output_kind"`
	ScoreDirection string             `json:"score_direction"`
	Status         string             `json:"status"` // ready | error | unavailable
	Detail         string             `json:"detail,omitempty"`
	ParityChecked  bool               `json:"parity_checked"`
	ParityOK       bool               `json:"parity_ok"`
	MaxAbsDiff     *float64           `json:"max_abs_diff,omitempty"`
	Tolerance      float64            `json:"tolerance,omitempty"`
	Metrics        map[string]float64 `json:"metrics,omitempty"`
}

// EngineStatus is returned in /api/v1/health and /api/v1/status.
type EngineStatus struct {
	Status       string        `json:"status"` // ready | unavailable | error
	LibraryPath  string        `json:"library_path,omitempty"`
	ORTVersion   string        `json:"ort_version,omitempty"`
	Detail       string        `json:"detail,omitempty"`
	ManifestPath string        `json:"manifest_path"`
	UpdatedAt    string        `json:"updated_at,omitempty"`
	LastScoredAt string        `json:"last_scored_at,omitempty"`
	ScoredDate   string        `json:"scored_date,omitempty"`
	ScoredCount  int           `json:"scored_count"`
	Models       []ModelStatus `json:"models"`
}

// RowScore holds in-process ONNX inference outputs for one stock row.
type RowScore struct {
	Symbol         string             `json:"symbol"`
	Date           string             `json:"date"`
	ScoreComposite float64            `json:"score_composite"`
	SignalLabel    string             `json:"signal_label"`
	AnomalyFlag    bool               `json:"anomaly_flag"`
	Scores         map[string]float64 `json:"scores"`
}

// onnxSession abstracts the CGO-backed ONNX Runtime session so !cgo builds cleanly.
type onnxSession interface {
	RunBatch(input []float32, rows, cols int64, outputKind string, outputIndex int) ([]float64, error)
	Close() error
}

// runtimeBackend abstracts environment initialization and session creation.
type runtimeBackend interface {
	Init(configuredLib string) (libPath string, version string, err error)
	OpenSession(onnxPath, inputName, outputName string) (onnxSession, error)
	Shutdown() error
}
