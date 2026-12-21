package api

import (
	"errors"
	"net/http"
	"net/mail"
	"strings"
	"time"

	"hajarkanan/backend/internal/auth"
	"hajarkanan/backend/internal/db"
)

type registerRequest struct {
	Email       string `json:"email"`
	Password    string `json:"password"`
	DisplayName string `json:"display_name"`
}

type loginRequest struct {
	Email    string `json:"email"`
	Password string `json:"password"`
}

func (s *Server) handleRegister(w http.ResponseWriter, r *http.Request) {
	if !s.regLimiter.allow(clientIP(r)) {
		writeError(w, http.StatusTooManyRequests, "RATE_LIMITED", "Too many registration attempts; try again shortly")
		return
	}
	var req registerRequest
	if err := readJSON(w, r, &req); err != nil {
		writeError(w, http.StatusBadRequest, "INVALID_JSON", "Invalid request body")
		return
	}
	email := strings.ToLower(strings.TrimSpace(req.Email))
	if _, err := mail.ParseAddress(email); err != nil {
		writeError(w, http.StatusBadRequest, "INVALID_EMAIL", "Please provide a valid email address")
		return
	}
	hash, err := auth.HashPassword(req.Password)
	if err != nil {
		writeError(w, http.StatusBadRequest, "WEAK_PASSWORD", err.Error())
		return
	}
	displayName := strings.TrimSpace(req.DisplayName)
	if displayName == "" {
		displayName = strings.Split(email, "@")[0]
	}
	if len(displayName) > 80 {
		displayName = displayName[:80]
	}

	user, err := s.store.CreateUser(r.Context(), email, hash, displayName, "user")
	if err != nil {
		if errors.Is(err, db.ErrAlreadyExists) {
			writeError(w, http.StatusConflict, "EMAIL_EXISTS", "Email is already registered")
			return
		}
		writeError(w, http.StatusInternalServerError, "DB_ERROR", "Failed to create account")
		return
	}

	rawTok, tokHash, err := auth.GenerateSessionToken()
	if err != nil {
		writeError(w, http.StatusInternalServerError, "SESSION_ERROR", "Failed to create session")
		return
	}
	expiresAt := time.Now().UTC().Add(s.cfg.SessionTTL)
	if err := s.store.CreateSession(r.Context(), user.ID, tokHash, expiresAt); err != nil {
		writeError(w, http.StatusInternalServerError, "SESSION_ERROR", "Failed to store session")
		return
	}
	auth.SetSessionCookie(w, rawTok, expiresAt, s.cfg.CookieSecure)
	writeJSON(w, http.StatusCreated, map[string]any{"user": user})
}

func (s *Server) handleLogin(w http.ResponseWriter, r *http.Request) {
	if !s.loginLimiter.allow(clientIP(r)) {
		writeError(w, http.StatusTooManyRequests, "RATE_LIMITED", "Too many login attempts; try again shortly")
		return
	}
	var req loginRequest
	if err := readJSON(w, r, &req); err != nil {
		writeError(w, http.StatusBadRequest, "INVALID_JSON", "Invalid request body")
		return
	}
	email := strings.ToLower(strings.TrimSpace(req.Email))
	if email == "" || req.Password == "" {
		writeError(w, http.StatusBadRequest, "MISSING_CREDENTIALS", "Email and password are required")
		return
	}

	user, err := s.store.GetUserByEmail(r.Context(), email)
	if err != nil {
		writeError(w, http.StatusUnauthorized, "INVALID_CREDENTIALS", "Invalid email or password")
		return
	}
	ok, err := auth.VerifyPassword(req.Password, user.PasswordHash)
	if err != nil || !ok {
		writeError(w, http.StatusUnauthorized, "INVALID_CREDENTIALS", "Invalid email or password")
		return
	}

	rawTok, tokHash, err := auth.GenerateSessionToken()
	if err != nil {
		writeError(w, http.StatusInternalServerError, "SESSION_ERROR", "Failed to create session")
		return
	}
	expiresAt := time.Now().UTC().Add(s.cfg.SessionTTL)
	if err := s.store.CreateSession(r.Context(), user.ID, tokHash, expiresAt); err != nil {
		writeError(w, http.StatusInternalServerError, "SESSION_ERROR", "Failed to store session")
		return
	}
	auth.SetSessionCookie(w, rawTok, expiresAt, s.cfg.CookieSecure)
	writeJSON(w, http.StatusOK, map[string]any{"user": user})
}

func (s *Server) handleLogout(w http.ResponseWriter, r *http.Request) {
	if raw := auth.ReadSessionCookie(r); raw != "" {
		_ = s.store.DeleteSession(r.Context(), auth.HashSessionToken(raw))
	}
	auth.ClearSessionCookie(w, s.cfg.CookieSecure)
	writeJSON(w, http.StatusOK, map[string]any{"ok": true})
}

func (s *Server) handleMe(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{"user": userFromContext(r)})
}
