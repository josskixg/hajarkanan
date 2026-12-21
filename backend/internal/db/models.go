package db

import (
	"errors"
	"time"
)

var (
	ErrNotFound          = errors.New("record not found")
	ErrAlreadyExists     = errors.New("record already exists")
	ErrPairingCodeUsed   = errors.New("pairing code already used")
	ErrPairingCodeExpire = errors.New("pairing code expired")
)

type User struct {
	ID           int64     `json:"id"`
	Email        string    `json:"email"`
	PasswordHash string    `json:"-"`
	DisplayName  string    `json:"display_name"`
	Role         string    `json:"role"`
	CreatedAt    time.Time `json:"created_at"`
	UpdatedAt    time.Time `json:"updated_at"`
}

type Session struct {
	ID        int64
	UserID    int64
	TokenHash string
	ExpiresAt time.Time
	CreatedAt time.Time
}

type WatchlistItem struct {
	UserID    int64     `json:"-"`
	Symbol    string    `json:"symbol"`
	Notes     string    `json:"notes"`
	CreatedAt time.Time `json:"created_at"`
}

type TelegramLink struct {
	UserID        int64     `json:"user_id"`
	ChatID        int64     `json:"chat_id"`
	Username      string    `json:"username"`
	AlertsEnabled bool      `json:"alerts_enabled"`
	LinkedAt      time.Time `json:"linked_at"`
}

type TelegramChat struct {
	ChatID        int64     `json:"chat_id"`
	Username      string    `json:"username"`
	FirstName     string    `json:"first_name"`
	AlertsEnabled bool      `json:"alerts_enabled"`
	LastSeenAt    time.Time `json:"last_seen_at"`
	CreatedAt     time.Time `json:"created_at"`
}

type DailyScore struct {
	AsOfDate         string             `json:"as_of_date"`
	Symbol           string             `json:"symbol"`
	ScoreComposite   float64            `json:"score_composite"`
	SignalLabel      string             `json:"signal_label"`
	AnomalyFlag      bool               `json:"anomaly_flag"`
	Scores           map[string]float64 `json:"scores"`
	ClosePrice       float64            `json:"close_price"`
	ValueIDR         float64            `json:"value_idr"`
	ChangePct        float64            `json:"change_pct"`
	InLiquidUniverse bool               `json:"in_liquid_universe"`
	ComputedAt       time.Time          `json:"computed_at"`
}

type PipelineJob struct {
	ID            int64      `json:"id"`
	TriggerSource string     `json:"trigger_source"`
	Status        string     `json:"status"`
	Command       string     `json:"command"`
	OutputTail    string     `json:"output_tail,omitempty"`
	ErrorMessage  string     `json:"error_message,omitempty"`
	StartedAt     time.Time  `json:"started_at"`
	FinishedAt    *time.Time `json:"finished_at,omitempty"`
}

type ModelRun struct {
	ID         int64     `json:"id"`
	ModelID    string    `json:"model_id"`
	Version    string    `json:"version"`
	Status     string    `json:"status"`
	MaxAbsDiff *float64  `json:"max_abs_diff,omitempty"`
	ParityOK   bool      `json:"parity_ok"`
	Detail     string    `json:"detail"`
	LoadedAt   time.Time `json:"loaded_at"`
}
