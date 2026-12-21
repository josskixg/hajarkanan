package auth

import (
	"strings"
	"testing"
)

func TestPasswordHashAndVerify(t *testing.T) {
	hash, err := HashPassword("strong-secret-pass")
	if err != nil {
		t.Fatalf("HashPassword failed: %v", err)
	}
	if !strings.HasPrefix(hash, "$argon2id$") {
		t.Fatalf("expected $argon2id$ prefix, got %q", hash)
	}

	ok, err := VerifyPassword("strong-secret-pass", hash)
	if err != nil || !ok {
		t.Fatalf("VerifyPassword should pass, got ok=%v err=%v", ok, err)
	}

	ok, err = VerifyPassword("wrong-password", hash)
	if err != nil || ok {
		t.Fatalf("VerifyPassword should fail on wrong password, got ok=%v err=%v", ok, err)
	}

	// Tamper with the encoded hash digest.
	tampered := hash[:len(hash)-2] + "AA"
	if tampered == hash {
		tampered = hash[:len(hash)-2] + "BB"
	}
	ok, _ = VerifyPassword("strong-secret-pass", tampered)
	if ok {
		t.Fatal("VerifyPassword should fail on tampered hash")
	}

	if _, err := HashPassword("short"); err != ErrWeakPassword {
		t.Fatalf("expected ErrWeakPassword, got %v", err)
	}
}

func TestSessionTokenGeneration(t *testing.T) {
	raw1, hash1, err := GenerateSessionToken()
	if err != nil {
		t.Fatalf("GenerateSessionToken failed: %v", err)
	}
	raw2, hash2, err := GenerateSessionToken()
	if err != nil {
		t.Fatalf("GenerateSessionToken failed: %v", err)
	}
	if raw1 == raw2 || hash1 == hash2 {
		t.Fatal("expected unique session tokens")
	}
	if HashSessionToken(raw1) != hash1 {
		t.Fatal("HashSessionToken mismatch")
	}
}

func TestPairingCodeGeneration(t *testing.T) {
	code, err := GeneratePairingCode()
	if err != nil {
		t.Fatalf("GeneratePairingCode failed: %v", err)
	}
	if len(code) != 8 {
		t.Fatalf("expected 8 char pairing code, got %d (%q)", len(code), code)
	}
	if got := NormalizePairingCode("  " + strings.ToLower(code) + " "); got != code {
		t.Fatalf("NormalizePairingCode mismatch: got %q want %q", got, code)
	}
}
