package telegram

import (
	"context"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"hajarkanan/backend/internal/db"
	"hajarkanan/backend/internal/inference"
	"hajarkanan/backend/internal/snapshot"
)

func TestParseCommandAndAuth(t *testing.T) {
	cases := []struct {
		in   string
		name string
		arg  string
		ok   bool
	}{
		{"/top 5", "top", "5", true},
		{"/Stock@HajarKananBot bbca", "stock", "bbca", true},
		{"/help", "help", "", true},
		{"hello", "", "", false},
	}
	for _, tc := range cases {
		cmd, ok := ParseCommand(tc.in)
		if ok != tc.ok || cmd.Name != tc.name || cmd.Arg != tc.arg {
			t.Fatalf("ParseCommand(%q) = (%+v,%v), want (%s,%s,%v)", tc.in, cmd, ok, tc.name, tc.arg, tc.ok)
		}
	}

	admins := map[int64]bool{42: true}
	if !IsAdminCommand("run_daily") || IsAdminCommand("top") {
		t.Fatal("admin command classification mismatch")
	}
	if !IsAdminChat(42, admins) || IsAdminChat(99, admins) {
		t.Fatal("admin chat authorization mismatch")
	}
}

func TestSplitMessageRespectsLimit(t *testing.T) {
	long := strings.Repeat("BBCA 9600 +1.0%\n", 400)
	chunks := SplitMessage(long, 4000)
	if len(chunks) < 2 {
		t.Fatalf("expected split chunks, got %d", len(chunks))
	}
	for i, c := range chunks {
		if len([]rune(c)) > 4000 {
			t.Fatalf("chunk %d exceeds limit: %d", i, len([]rune(c)))
		}
	}
}

func TestDispatchAdminGuardAndPairing(t *testing.T) {
	ctx := context.Background()
	store, err := db.Open(filepath.Join(t.TempDir(), "tg.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = store.Close() }()

	u, _ := store.CreateUser(ctx, "t@example.com", "h", "T", "user")
	_ = store.CreatePairingCode(ctx, u.ID, "PAIR2345", time.Now().UTC().Add(10*time.Minute))

	loader := snapshot.NewLoader(t.TempDir())
	eng := inference.NewEngine(t.TempDir(), "", store)
	bot := NewBot("", "testbot", map[int64]bool{100: true}, store, loader, eng, AdminCallbacks{})

	if reply := bot.DispatchCommand(ctx, 999, "user", ParsedCommand{Name: "run_daily"}); !strings.Contains(strings.ToLower(reply), "ditolak") {
		t.Fatalf("expected admin rejection, got %q", reply)
	}
	if reply := bot.DispatchCommand(ctx, 777, "alice", ParsedCommand{Name: "pair", Arg: "pair2345"}); !strings.Contains(strings.ToLower(reply), "berhasil") {
		t.Fatalf("expected pairing success, got %q", reply)
	}
	if reply := bot.DispatchCommand(ctx, 777, "alice", ParsedCommand{Name: "watch", Arg: "bbca"}); !strings.Contains(reply, "BBCA") {
		t.Fatalf("expected watch confirmation, got %q", reply)
	}
}
