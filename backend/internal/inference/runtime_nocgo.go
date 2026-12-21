//go:build !cgo

package inference

import "errors"

type nocgoBackend struct{}

func newRuntimeBackend() runtimeBackend {
	return &nocgoBackend{}
}

func (b *nocgoBackend) Init(_ string) (string, string, error) {
	return "", "", errors.New("binary compiled with CGO_ENABLED=0; rebuild with CGO_ENABLED=1 for ONNX Runtime inference")
}

func (b *nocgoBackend) OpenSession(_, _, _ string) (onnxSession, error) {
	return nil, errors.New("ONNX Runtime unavailable (CGO disabled)")
}

func (b *nocgoBackend) Shutdown() error {
	return nil
}
