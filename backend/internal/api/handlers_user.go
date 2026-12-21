package api

import (
	"errors"
	"fmt"
	"net/http"
	"strconv"
	"time"

	"hajarkanan/backend/internal/auth"
	"hajarkanan/backend/internal/db"
	"hajarkanan/backend/internal/snapshot"
)

func (s *Server) handleWatchlistGet(w http.ResponseWriter, r *http.Request) {
	u := userFromContext(r)
	wl, err := s.store.ListWatchlist(r.Context(), u.ID)
	if err != nil {
		writeError(w, http.StatusInternalServerError, "DB_ERROR", "Failed to load watchlist")
		return
	}
	var scores map[string]db.DailyScore
	if snap := s.loader.Snapshot(); snap != nil && snap.AsOfDate != "" {
		scores, _ = s.store.ListDailyScoresByDate(r.Context(), snap.AsOfDate)
	}
	items := make([]map[string]any, 0, len(wl))
	for _, it := range wl {
		var latest map[string]any
		if row, ok := s.loader.RowBySymbol(it.Symbol); ok {
			latest = map[string]any{
				"symbol":          row.Symbol,
				"date":            row.Date,
				"close":           row.Close,
				"change_pct":      row.ChangePct,
				"value_idr":       row.ValueIDR,
				"score_composite": nil,
				"signal_label":    "unscored",
				"anomaly_flag":    false,
			}
			if sc, ok := scores[it.Symbol]; ok {
				latest["score_composite"] = sc.ScoreComposite
				latest["signal_label"] = sc.SignalLabel
				latest["anomaly_flag"] = sc.AnomalyFlag
			}
		}
		items = append(items, map[string]any{
			"symbol":     it.Symbol,
			"notes":      it.Notes,
			"created_at": it.CreatedAt,
			"latest":     latest,
		})
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": items})
}

func (s *Server) handleWatchlistPost(w http.ResponseWriter, r *http.Request) {
	u := userFromContext(r)
	var req struct {
		Symbol string `json:"symbol"`
		Notes  string `json:"notes"`
	}
	if err := readJSON(w, r, &req); err != nil {
		writeError(w, http.StatusBadRequest, "INVALID_JSON", "Invalid request body")
		return
	}
	sym, err := snapshot.ValidateSymbol(req.Symbol)
	if err != nil {
		writeError(w, http.StatusBadRequest, "INVALID_SYMBOL", "Invalid stock symbol")
		return
	}
	if len(req.Notes) > 500 {
		req.Notes = req.Notes[:500]
	}
	it, err := s.store.UpsertWatchlistItem(r.Context(), u.ID, sym, req.Notes)
	if err != nil {
		writeError(w, http.StatusInternalServerError, "DB_ERROR", "Failed to save watchlist item")
		return
	}
	writeJSON(w, http.StatusCreated, map[string]any{"item": it})
}

func (s *Server) handleWatchlistDelete(w http.ResponseWriter, r *http.Request) {
	u := userFromContext(r)
	sym, err := snapshot.ValidateSymbol(r.PathValue("symbol"))
	if err != nil {
		writeError(w, http.StatusBadRequest, "INVALID_SYMBOL", "Invalid stock symbol")
		return
	}
	if _, err := s.store.DeleteWatchlistItem(r.Context(), u.ID, sym); err != nil {
		writeError(w, http.StatusInternalServerError, "DB_ERROR", "Failed to delete watchlist item")
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"ok": true})
}

func (s *Server) handleTelegramLinkGet(w http.ResponseWriter, r *http.Request) {
	u := userFromContext(r)
	link, err := s.store.GetTelegramLinkByUser(r.Context(), u.ID)
	botUsername := s.botUsername()
	if err != nil {
		if errors.Is(err, db.ErrNotFound) {
			writeJSON(w, http.StatusOK, map[string]any{
				"linked":         false,
				"chat_id_masked": "",
				"username":       "",
				"linked_at":      nil,
				"alerts_enabled": false,
				"bot_username":   botUsername,
			})
			return
		}
		writeError(w, http.StatusInternalServerError, "DB_ERROR", "Failed to load Telegram link")
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"linked":         true,
		"chat_id_masked": maskChatID(link.ChatID),
		"username":       link.Username,
		"linked_at":      link.LinkedAt,
		"alerts_enabled": link.AlertsEnabled,
		"bot_username":   botUsername,
	})
}

func (s *Server) handleTelegramPairingCode(w http.ResponseWriter, r *http.Request) {
	u := userFromContext(r)
	code, err := auth.GeneratePairingCode()
	if err != nil {
		writeError(w, http.StatusInternalServerError, "PAIRING_ERROR", "Failed to generate pairing code")
		return
	}
	expiresAt := time.Now().UTC().Add(auth.PairingTTL)
	if err := s.store.CreatePairingCode(r.Context(), u.ID, code, expiresAt); err != nil {
		writeError(w, http.StatusInternalServerError, "DB_ERROR", "Failed to store pairing code")
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"code":         code,
		"expires_at":   expiresAt.Format(time.RFC3339),
		"bot_username": s.botUsername(),
	})
}

func (s *Server) handleTelegramLinkDelete(w http.ResponseWriter, r *http.Request) {
	u := userFromContext(r)
	if err := s.store.DeleteTelegramLink(r.Context(), u.ID); err != nil {
		writeError(w, http.StatusInternalServerError, "DB_ERROR", "Failed to unlink Telegram")
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"ok": true})
}

func (s *Server) handleTelegramPreferences(w http.ResponseWriter, r *http.Request) {
	u := userFromContext(r)
	var req struct {
		AlertsEnabled *bool `json:"alerts_enabled"`
	}
	if err := readJSON(w, r, &req); err != nil || req.AlertsEnabled == nil {
		writeError(w, http.StatusBadRequest, "INVALID_JSON", "alerts_enabled boolean is required")
		return
	}
	link, err := s.store.GetTelegramLinkByUser(r.Context(), u.ID)
	if err != nil {
		if errors.Is(err, db.ErrNotFound) {
			writeError(w, http.StatusNotFound, "NOT_LINKED", "No Telegram account is linked")
			return
		}
		writeError(w, http.StatusInternalServerError, "DB_ERROR", "Failed to load Telegram link")
		return
	}
	if err := s.store.SetTelegramLinkAlerts(r.Context(), u.ID, *req.AlertsEnabled); err != nil {
		writeError(w, http.StatusInternalServerError, "DB_ERROR", "Failed to update preferences")
		return
	}
	_ = s.store.SetTelegramChatAlerts(r.Context(), link.ChatID, *req.AlertsEnabled)
	writeJSON(w, http.StatusOK, map[string]any{"alerts_enabled": *req.AlertsEnabled})
}

func (s *Server) botUsername() string {
	if s.bot != nil && s.bot.Username() != "" {
		return s.bot.Username()
	}
	return s.cfg.TelegramBotUsername
}

func maskChatID(id int64) string {
	s := strconv.FormatInt(id, 10)
	if len(s) <= 4 {
		return "****"
	}
	return fmt.Sprintf("%s***%s", s[:2], s[len(s)-2:])
}
