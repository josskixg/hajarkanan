package telegram

import (
	"context"
	"errors"
	"fmt"
	"log"
	"sort"
	"strconv"
	"strings"
	"time"

	"hajarkanan/backend/internal/auth"
	"hajarkanan/backend/internal/db"
	"hajarkanan/backend/internal/snapshot"
)

func (b *Bot) handleMessage(ctx context.Context, msg *tgMessage) {
	chatID := msg.Chat.ID
	username := msg.Chat.Username
	firstName := msg.Chat.FirstName
	if msg.From != nil {
		if username == "" {
			username = msg.From.Username
		}
		if firstName == "" {
			firstName = msg.From.FirstName
		}
	}
	_ = b.store.UpsertTelegramChat(ctx, chatID, username, firstName)

	cmd, ok := ParseCommand(msg.Text)
	if !ok {
		return
	}
	reply := b.DispatchCommand(ctx, chatID, username, cmd)
	if reply != "" {
		if err := b.SendMessage(ctx, chatID, reply); err != nil {
			log.Printf("[telegram] send reply error to %d: %v", chatID, err)
		}
	}
}

func (b *Bot) DispatchCommand(ctx context.Context, chatID int64, username string, cmd ParsedCommand) string {
	if IsAdminCommand(cmd.Name) && !IsAdminChat(chatID, b.adminChats) {
		return "Akses ditolak: perintah ini khusus admin."
	}

	switch cmd.Name {
	case "start", "help":
		return strings.Join([]string{
			"Selamat datang di hajarkanan IDX Screener Bot.",
			"",
			"Perintah publik:",
			"/top [N] — Top N sinyal saham likuid (default 10)",
			"/stock <KODE> — Ringkasan harga, skor & flag saham",
			"/watch <KODE> — Tambah ke watchlist chat ini",
			"/unwatch <KODE> — Hapus dari watchlist chat ini",
			"/watchlist — Lihat watchlist & skor terbaru",
			"/pair <CODE> — Hubungkan chat ke akun web",
			"/alerts on|off — Aktif/nonaktifkan alert harian",
			"/status — Status data & ONNX Runtime",
			"/model — Ringkasan model aktif & parity check",
			"/help — Tampilkan bantuan ini",
		}, "\n")

	case "pair":
		code := auth.NormalizePairingCode(cmd.Arg)
		if code == "" {
			return "Format: /pair <CODE>\nBuat kode di halaman Telegram pada web app."
		}
		userID, err := b.store.RedeemPairingCode(ctx, code, chatID, username, time.Now().UTC())
		if err != nil {
			switch {
			case errors.Is(err, db.ErrNotFound):
				return "Kode pairing tidak ditemukan."
			case errors.Is(err, db.ErrPairingCodeUsed):
				return "Kode pairing sudah pernah digunakan."
			case errors.Is(err, db.ErrPairingCodeExpire):
				return "Kode pairing sudah kedaluwarsa. Buat kode baru di web app."
			default:
				return "Gagal memproses pairing: " + err.Error()
			}
		}
		return fmt.Sprintf("Berhasil terhubung ke akun web (user #%d). Alert harian aktif.", userID)

	case "top":
		n := 10
		if cmd.Arg != "" {
			if parsed, err := strconv.Atoi(strings.TrimSpace(cmd.Arg)); err == nil && parsed > 0 {
				n = parsed
			}
		}
		if n > 25 {
			n = 25
		}
		return b.formatTop(ctx, n)

	case "stock":
		sym, err := snapshot.ValidateSymbol(cmd.Arg)
		if err != nil {
			return "Format: /stock BBCA"
		}
		return b.formatStock(ctx, sym)

	case "watch":
		sym, err := snapshot.ValidateSymbol(cmd.Arg)
		if err != nil {
			return "Format: /watch BBCA"
		}
		_ = b.store.UpsertTelegramChat(ctx, chatID, username, "")
		if err := b.store.AddTelegramWatch(ctx, chatID, sym); err != nil {
			return "Gagal menambah watchlist: " + err.Error()
		}
		return fmt.Sprintf("%s ditambahkan ke watchlist chat ini.", sym)

	case "unwatch":
		sym, err := snapshot.ValidateSymbol(cmd.Arg)
		if err != nil {
			return "Format: /unwatch BBCA"
		}
		removed, err := b.store.RemoveTelegramWatch(ctx, chatID, sym)
		if err != nil {
			return "Gagal menghapus watchlist: " + err.Error()
		}
		if !removed {
			return fmt.Sprintf("%s tidak ada di watchlist chat ini.", sym)
		}
		return fmt.Sprintf("%s dihapus dari watchlist chat ini.", sym)

	case "watchlist":
		return b.formatWatchlist(ctx, chatID)

	case "alerts":
		arg := strings.ToLower(strings.TrimSpace(cmd.Arg))
		_ = b.store.UpsertTelegramChat(ctx, chatID, username, "")
		switch arg {
		case "on":
			_ = b.store.SetTelegramChatAlerts(ctx, chatID, true)
			return "Alert harian Telegram: AKTIF."
		case "off":
			_ = b.store.SetTelegramChatAlerts(ctx, chatID, false)
			return "Alert harian Telegram: NONAKTIF."
		default:
			return "Format: /alerts on atau /alerts off"
		}

	case "status":
		return b.formatStatus()

	case "model":
		return b.formatModels()

	case "run_daily":
		if b.callbacks.RunDaily == nil {
			return "Pipeline trigger belum dikonfigurasi."
		}
		job, err := b.callbacks.RunDaily(ctx, "telegram")
		if err != nil {
			return "Gagal menjalankan pipeline: " + err.Error()
		}
		return fmt.Sprintf("Pipeline daily dimulai (job #%d, status: %s).", job.ID, job.Status)

	case "reload_models":
		if b.callbacks.ReloadModels == nil {
			return "Model reload belum dikonfigurasi."
		}
		st := b.callbacks.ReloadModels(ctx)
		return fmt.Sprintf("Reload model selesai. ONNX: %s (%s)", st.Status, st.Detail)

	case "broadcast":
		text := strings.TrimSpace(cmd.Arg)
		if text == "" {
			return "Format: /broadcast <pesan>"
		}
		chats, err := b.store.ListAllTelegramChats(ctx)
		if err != nil {
			return "Gagal membaca daftar chat: " + err.Error()
		}
		sent := 0
		for _, c := range chats {
			if err := b.SendMessage(ctx, c.ChatID, text); err == nil {
				sent++
			}
			time.Sleep(40 * time.Millisecond)
		}
		return fmt.Sprintf("Broadcast terkirim ke %d/%d chat.", sent, len(chats))

	default:
		return "Perintah tidak dikenal. Ketik /help untuk daftar perintah."
	}
}

func (b *Bot) formatTop(ctx context.Context, n int) string {
	snap := b.loader.Snapshot()
	if snap == nil || len(snap.Rows) == 0 {
		return "Belum ada snapshot data. Jalankan pipeline terlebih dahulu."
	}
	scores, _ := b.store.ListDailyScoresByDate(ctx, snap.AsOfDate)
	type entry struct {
		row   snapshot.SnapshotRow
		score *db.DailyScore
	}
	entries := make([]entry, 0, len(snap.Rows))
	for _, r := range snap.Rows {
		if !r.InLiquidUniverse {
			continue
		}
		var sp *db.DailyScore
		if s, ok := scores[r.Symbol]; ok {
			sc := s
			sp = &sc
		}
		entries = append(entries, entry{row: r, score: sp})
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
	if len(entries) > n {
		entries = entries[:n]
	}
	if len(entries) == 0 {
		return fmt.Sprintf("Tidak ada saham likuid pada %s.", snap.AsOfDate)
	}
	var sb strings.Builder
	fmt.Fprintf(&sb, "Top %d Saham Likuid (%s)\n", len(entries), snap.AsOfDate)
	for i, e := range entries {
		scoreStr := "n/a"
		label := "unscored"
		if e.score != nil {
			scoreStr = fmt.Sprintf("%.3f", e.score.ScoreComposite)
			label = e.score.SignalLabel
		}
		fmt.Fprintf(&sb, "%d. %s | %.0f (%+.2f%%) | Skor %s [%s]\n",
			i+1, e.row.Symbol, e.row.Close, e.row.ChangePct, scoreStr, label)
	}
	return strings.TrimSpace(sb.String())
}

func (b *Bot) formatStock(ctx context.Context, sym string) string {
	row, ok := b.loader.RowBySymbol(sym)
	if !ok {
		return fmt.Sprintf("Saham %s tidak ditemukan di snapshot terbaru.", sym)
	}
	snap := b.loader.Snapshot()
	asOf := row.Date
	if snap != nil && snap.AsOfDate != "" {
		asOf = snap.AsOfDate
	}
	scores, _ := b.store.ListDailyScoresByDate(ctx, asOf)
	var sb strings.Builder
	fmt.Fprintf(&sb, "%s (%s)\n", row.Symbol, asOf)
	fmt.Fprintf(&sb, "Close: %.0f (%+.2f%%)\n", row.Close, row.ChangePct)
	fmt.Fprintf(&sb, "Value: Rp %.2f M | Med20D: Rp %.2f M\n", row.ValueIDR/1e9, row.MedianValue20D/1e9)
	if row.ForeignAvailable && row.ForeignNet != nil {
		fmt.Fprintf(&sb, "Foreign Net: Rp %.2f M\n", *row.ForeignNet/1e9)
	} else {
		sb.WriteString("Foreign Net: tidak tersedia\n")
	}
	if row.FrequencyAvailable && row.Frequency != nil {
		fmt.Fprintf(&sb, "Frequency: %.0f\n", *row.Frequency)
	}
	fmt.Fprintf(&sb, "Likuid: %v | Suspended: %v\n", row.InLiquidUniverse, row.IsSuspended)
	if sc, ok := scores[row.Symbol]; ok {
		fmt.Fprintf(&sb, "Skor Komposit: %.3f [%s] Anomaly=%v", sc.ScoreComposite, sc.SignalLabel, sc.AnomalyFlag)
	} else {
		sb.WriteString("Skor ONNX: belum tersedia")
	}
	return sb.String()
}

func (b *Bot) formatWatchlist(ctx context.Context, chatID int64) string {
	syms, err := b.store.ListTelegramWatchlist(ctx, chatID)
	if err != nil {
		return "Gagal membaca watchlist: " + err.Error()
	}
	if len(syms) == 0 {
		return "Watchlist kosong. Gunakan /watch BBCA untuk menambah."
	}
	snap := b.loader.Snapshot()
	var scores map[string]db.DailyScore
	asOf := "-"
	if snap != nil {
		asOf = snap.AsOfDate
		scores, _ = b.store.ListDailyScoresByDate(ctx, asOf)
	}
	var sb strings.Builder
	fmt.Fprintf(&sb, "Watchlist Anda (%s):\n", asOf)
	for _, s := range syms {
		row, hasRow := b.loader.RowBySymbol(s)
		sc, hasScore := scores[s]
		if !hasRow {
			fmt.Fprintf(&sb, "- %s (tidak ada di snapshot)\n", s)
			continue
		}
		if hasScore {
			fmt.Fprintf(&sb, "- %s | %.0f (%+.2f%%) | Skor %.3f [%s]\n", s, row.Close, row.ChangePct, sc.ScoreComposite, sc.SignalLabel)
		} else {
			fmt.Fprintf(&sb, "- %s | %.0f (%+.2f%%) | belum diskor\n", s, row.Close, row.ChangePct)
		}
	}
	return strings.TrimSpace(sb.String())
}

func (b *Bot) formatStatus() string {
	ps := b.loader.PipelineStatus()
	eng := b.engine.Status()
	var sb strings.Builder
	sb.WriteString("Status hajarkanan:\n")
	if ps != nil {
		fmt.Fprintf(&sb, "Data As Of: %s\n", ps.AsOfDate)
		fmt.Fprintf(&sb, "Simbol: %d total / %d likuid\n", ps.TotalSymbols, ps.LiquidSymbols)
		fmt.Fprintf(&sb, "Foreign: %.1f%% | Frequency: %.1f%%\n", ps.ForeignAvailablePct, ps.FrequencyAvailablePct)
	} else {
		sb.WriteString("Pipeline Status: belum tersedia\n")
	}
	fmt.Fprintf(&sb, "ONNX: %s\n", eng.Status)
	if eng.Detail != "" {
		fmt.Fprintf(&sb, "Detail: %s", eng.Detail)
	}
	return strings.TrimSpace(sb.String())
}

func (b *Bot) formatModels() string {
	eng := b.engine.Status()
	if len(eng.Models) == 0 {
		return fmt.Sprintf("Tidak ada model aktif. ONNX: %s (%s)", eng.Status, eng.Detail)
	}
	var sb strings.Builder
	fmt.Fprintf(&sb, "Model Aktif (ONNX: %s):\n", eng.Status)
	for _, m := range eng.Models {
		parity := "n/a"
		if m.ParityChecked {
			if m.ParityOK {
				parity = "OK"
			} else {
				parity = "FAIL"
			}
		}
		fmt.Fprintf(&sb, "- %s [%s] parity=%s\n", m.ID, m.Status, parity)
	}
	return strings.TrimSpace(sb.String())
}
