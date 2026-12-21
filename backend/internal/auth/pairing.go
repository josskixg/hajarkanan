package auth

import (
	"crypto/rand"
	"fmt"
	"math/big"
	"strings"
	"time"
)

const (
	// Omit ambiguous characters (0/O, 1/I/L).
	pairingAlphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
	pairingLength   = 8
	PairingTTL      = 15 * time.Minute
)

func GeneratePairingCode() (string, error) {
	out := make([]byte, pairingLength)
	max := big.NewInt(int64(len(pairingAlphabet)))
	for i := range out {
		n, err := rand.Int(rand.Reader, max)
		if err != nil {
			return "", fmt.Errorf("generate pairing code: %w", err)
		}
		out[i] = pairingAlphabet[n.Int64()]
	}
	return string(out), nil
}

func NormalizePairingCode(code string) string {
	return strings.ToUpper(strings.TrimSpace(code))
}
