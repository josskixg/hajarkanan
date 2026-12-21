//go:build cgo

package inference

import (
	"errors"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"runtime"
	"sync"

	ort "github.com/yalue/onnxruntime_go"
)

type cgoBackend struct {
	mu          sync.Mutex
	initialized bool
	libPath     string
}

func newRuntimeBackend() runtimeBackend {
	return &cgoBackend{}
}

func (b *cgoBackend) Init(configuredLib string) (string, string, error) {
	b.mu.Lock()
	defer b.mu.Unlock()

	if b.initialized {
		return b.libPath, ort.GetVersion(), nil
	}

	candidates := detectONNXRuntimeLibs(configuredLib)
	if len(candidates) == 0 {
		return "", "", errors.New("ONNX Runtime shared library not found; set ONNX_RUNTIME_LIB or install onnxruntime")
	}

	var lastErr error
	for _, cand := range candidates {
		if _, err := os.Stat(cand); err != nil {
			lastErr = fmt.Errorf("%s: %w", cand, err)
			continue
		}
		ort.SetSharedLibraryPath(cand)
		if err := ort.InitializeEnvironment(ort.WithLogLevelError()); err != nil {
			lastErr = fmt.Errorf("init %s: %w", cand, err)
			continue
		}
		b.initialized = true
		b.libPath = cand
		return cand, ort.GetVersion(), nil
	}
	if lastErr == nil {
		lastErr = errors.New("no usable ONNX Runtime shared library found")
	}
	return "", "", lastErr
}

func (b *cgoBackend) OpenSession(onnxPath, inputName, outputName string) (onnxSession, error) {
	b.mu.Lock()
	initOK := b.initialized
	b.mu.Unlock()
	if !initOK {
		return nil, errors.New("ONNX Runtime environment not initialized")
	}

	inputsInfo, outputsInfo, err := ort.GetInputOutputInfo(onnxPath)
	if err != nil {
		return nil, fmt.Errorf("inspect model I/O %s: %w", filepath.Base(onnxPath), err)
	}
	if inputName == "" && len(inputsInfo) > 0 {
		inputName = inputsInfo[0].Name
	}
	if outputName == "" && len(outputsInfo) > 0 {
		outputName = pickDefaultOutput(outputsInfo)
	}
	if inputName == "" || outputName == "" {
		return nil, fmt.Errorf("model %s has missing input/output names", filepath.Base(onnxPath))
	}

	sess, err := ort.NewDynamicAdvancedSession(onnxPath, []string{inputName}, []string{outputName}, nil)
	if err != nil {
		return nil, fmt.Errorf("create ORT session %s (in=%q out=%q): %w", filepath.Base(onnxPath), inputName, outputName, err)
	}
	return &cgoSession{sess: sess}, nil
}

func (b *cgoBackend) Shutdown() error {
	b.mu.Lock()
	defer b.mu.Unlock()
	if !b.initialized {
		return nil
	}
	b.initialized = false
	return ort.DestroyEnvironment()
}

func pickDefaultOutput(outputs []ort.InputOutputInfo) string {
	// Prefer "probabilities" or "scores" when exported from sklearn/lightgbm.
	for _, o := range outputs {
		if o.Name == "probabilities" || o.Name == "scores" || o.Name == "variable" {
			return o.Name
		}
	}
	return outputs[0].Name
}

type cgoSession struct {
	mu   sync.Mutex
	sess *ort.DynamicAdvancedSession
}

// RunBatch runs [rows, cols] float32 input and extracts one float64 score per row.
// Supports:
//   - float32/float64 tensors of shape [rows], [rows, 1], or [rows, K] (selecting outputIndex)
//   - int64 tensors (cast to float64)
//   - ONNX zipmap outputs (Sequence<Map<int64|string, float32|float64>>) selecting class key == outputIndex
func (s *cgoSession) RunBatch(input []float32, rows, cols int64, outputKind string, outputIndex int) ([]float64, error) {
	if rows <= 0 || cols <= 0 {
		return []float64{}, nil
	}
	s.mu.Lock()
	defer s.mu.Unlock()

	if s.sess == nil {
		return nil, errors.New("session is closed")
	}

	shape := ort.NewShape(rows, cols)
	inTensor, err := ort.NewTensor(shape, input)
	if err != nil {
		return nil, fmt.Errorf("create input tensor: %w", err)
	}
	defer func() { _ = inTensor.Destroy() }()

	outputs := []ort.Value{nil}
	if err := s.sess.Run([]ort.Value{inTensor}, outputs); err != nil {
		return nil, fmt.Errorf("ort run: %w", err)
	}
	outVal := outputs[0]
	if outVal == nil {
		return nil, errors.New("ort run returned nil output")
	}
	defer func() { _ = outVal.Destroy() }()

	return extractBatchScores(outVal, int(rows), outputKind, outputIndex)
}

func (s *cgoSession) Close() error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.sess == nil {
		return nil
	}
	err := s.sess.Destroy()
	s.sess = nil
	return err
}

func extractBatchScores(v ort.Value, rows int, outputKind string, outputIndex int) ([]float64, error) {
	switch tv := v.(type) {
	case *ort.Tensor[float32]:
		data := tv.GetData()
		return sliceTensorFloat32(data, tv.GetShape(), rows, outputIndex)
	case *ort.Tensor[float64]:
		data := tv.GetData()
		return sliceTensorFloat64(data, tv.GetShape(), rows, outputIndex)
	case *ort.Tensor[int64]:
		data := tv.GetData()
		f := make([]float64, len(data))
		for i, x := range data {
			f[i] = float64(x)
		}
		return sliceTensorFloat64(f, tv.GetShape(), rows, outputIndex)
	case *ort.Sequence:
		vals, err := tv.GetValues()
		if err != nil {
			return nil, fmt.Errorf("sequence get values: %w", err)
		}
		defer func() {
			for _, elem := range vals {
				if elem != nil {
					_ = elem.Destroy()
				}
			}
		}()
		if len(vals) != rows {
			return nil, fmt.Errorf("zipmap sequence length %d != rows %d", len(vals), rows)
		}
		out := make([]float64, rows)
		for i, elem := range vals {
			m, ok := elem.(*ort.Map)
			if !ok {
				return nil, fmt.Errorf("sequence element %d is %T, expected *ort.Map", i, elem)
			}
			val, err := extractMapClassScore(m, outputIndex, outputKind)
			if err != nil {
				return nil, fmt.Errorf("row %d map extract: %w", i, err)
			}
			out[i] = val
		}
		return out, nil
	default:
		return nil, fmt.Errorf("unsupported ONNX output type: %T", v)
	}
}

func sliceTensorFloat32(data []float32, shape ort.Shape, rows, outputIndex int) ([]float64, error) {
	f := make([]float64, len(data))
	for i, x := range data {
		f[i] = float64(x)
	}
	return sliceTensorFloat64(f, shape, rows, outputIndex)
}

func sliceTensorFloat64(data []float64, shape ort.Shape, rows, outputIndex int) ([]float64, error) {
	out := make([]float64, rows)
	if len(data) == rows {
		for i := 0; i < rows; i++ {
			out[i] = sanitizeFloat(data[i])
		}
		return out, nil
	}
	if len(shape) >= 2 && int(shape[0]) == rows {
		stride := len(data) / rows
		if stride > 0 {
			idx := outputIndex
			if idx < 0 || idx >= stride {
				idx = stride - 1
			}
			for i := 0; i < rows; i++ {
				out[i] = sanitizeFloat(data[i*stride+idx])
			}
			return out, nil
		}
	}
	return nil, fmt.Errorf("unexpected output tensor shape %v (len=%d) for %d rows", shape, len(data), rows)
}

func extractMapClassScore(m *ort.Map, outputIndex int, _ string) (float64, error) {
	keysVal, valsVal, err := m.GetKeysAndValues()
	if err != nil {
		return 0, err
	}
	defer func() {
		if keysVal != nil {
			_ = keysVal.Destroy()
		}
		if valsVal != nil {
			_ = valsVal.Destroy()
		}
	}()

	var vals []float64
	switch vt := valsVal.(type) {
	case *ort.Tensor[float32]:
		d := vt.GetData()
		vals = make([]float64, len(d))
		for i, x := range d {
			vals[i] = float64(x)
		}
	case *ort.Tensor[float64]:
		d := vt.GetData()
		vals = make([]float64, len(d))
		copy(vals, d)
	default:
		return 0, fmt.Errorf("unsupported zipmap value type %T", valsVal)
	}
	if len(vals) == 0 {
		return 0, errors.New("empty zipmap values")
	}

	if kt, ok := keysVal.(*ort.Tensor[int64]); ok {
		for i, k := range kt.GetData() {
			if int(k) == outputIndex && i < len(vals) {
				return sanitizeFloat(vals[i]), nil
			}
		}
	}
	if outputIndex >= 0 && outputIndex < len(vals) {
		return sanitizeFloat(vals[outputIndex]), nil
	}
	return sanitizeFloat(vals[len(vals)-1]), nil
}

func sanitizeFloat(v float64) float64 {
	if math.IsNaN(v) || math.IsInf(v, 0) {
		return 0
	}
	return v
}

func detectONNXRuntimeLibs(configured string) []string {
	var list []string
	seen := map[string]bool{}
	add := func(p string) {
		if p == "" {
			return
		}
		clean := filepath.Clean(p)
		if !seen[clean] {
			seen[clean] = true
			list = append(list, clean)
		}
	}

	// Explicit env var always wins first.
	if configured != "" {
		add(configured)
		return list
	}

	if runtime.GOOS == "windows" {
		// Prefer Python venv onnxruntime DLL first because System32 often ships an older ABI.
		relVenvs := []string{
			filepath.Join("ml", ".venv", "Lib", "site-packages", "onnxruntime", "capi", "onnxruntime.dll"),
			filepath.Join("..", "ml", ".venv", "Lib", "site-packages", "onnxruntime", "capi", "onnxruntime.dll"),
			filepath.Join(".venv", "Lib", "site-packages", "onnxruntime", "capi", "onnxruntime.dll"),
		}
		for _, p := range relVenvs {
			add(p)
		}
		add(filepath.Join("lib", "onnxruntime.dll"))
		add(`C:\Program Files\onnxruntime\lib\onnxruntime.dll`)
		add(`C:\Windows\System32\onnxruntime.dll`)
	} else {
		relVenvs := []string{
			filepath.Join("ml", ".venv", "lib"),
			filepath.Join("..", "ml", ".venv", "lib"),
			filepath.Join(".venv", "lib"),
		}
		for _, base := range relVenvs {
			matches, _ := filepath.Glob(filepath.Join(base, "python*", "site-packages", "onnxruntime", "capi", "libonnxruntime.so*"))
			for _, m := range matches {
				add(m)
			}
		}
		for _, p := range []string{
			"/usr/local/lib/libonnxruntime.so",
			"/usr/lib/libonnxruntime.so",
			"/usr/lib/x86_64-linux-gnu/libonnxruntime.so",
			"/usr/lib/aarch64-linux-gnu/libonnxruntime.so",
			"lib/libonnxruntime.so",
		} {
			add(p)
		}
	}
	return list
}
