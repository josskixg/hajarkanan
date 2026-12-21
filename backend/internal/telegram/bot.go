package telegram

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net/http"
	"strings"
	"sync"
	"time"

	"hajarkanan/backend/internal/db"
	"hajarkanan/backend/internal/inference"
	"hajarkanan/backend/internal/snapshot"
)

const maxTelegramLen = 4000

type AdminCallbacks struct {
	RunDaily     func(ctx context.Context, trigger string) (*db.PipelineJob, error)
	ReloadModels func(ctx context.Context) inference.EngineStatus
}

type Bot struct {
	token       string
	botUsername string
	adminChats  map[int64]bool
	store       *db.DB
	loader      *snapshot.Loader
	engine      *inference.Engine
	callbacks   AdminCallbacks
	client      *http.Client
	apiBase     string

	mu        sync.RWMutex
	running   bool
	lastError string
}

type Status struct {
	Enabled     bool   `json:"enabled"`
	Running     bool   `json:"running"`
	BotUsername string `json:"bot_username,omitempty"`
	LastError   string `json:"last_error,omitempty"`
}

func NewBot(token, username string, adminChats map[int64]bool, store *db.DB, loader *snapshot.Loader, engine *inference.Engine, cb AdminCallbacks) *Bot {
	return &Bot{
		token:       strings.TrimSpace(token),
		botUsername: strings.TrimPrefix(strings.TrimSpace(username), "@"),
		adminChats:  adminChats,
		store:       store,
		loader:      loader,
		engine:      engine,
		callbacks:   cb,
		client:      &http.Client{Timeout: 35 * time.Second},
		apiBase:     "https://api.telegram.org",
	}
}

func (b *Bot) Enabled() bool {
	return b.token != ""
}

func (b *Bot) Username() string {
	return b.botUsername
}

func (b *Bot) Status() Status {
	b.mu.RLock()
	defer b.mu.RUnlock()
	return Status{
		Enabled:     b.Enabled(),
		Running:     b.running,
		BotUsername: b.botUsername,
		LastError:   b.lastError,
	}
}

func (b *Bot) Start(ctx context.Context) {
	if !b.Enabled() {
		return
	}
	b.mu.Lock()
	if b.running {
		b.mu.Unlock()
		return
	}
	b.running = true
	b.mu.Unlock()

	go func() {
		defer func() {
			b.mu.Lock()
			b.running = false
			b.mu.Unlock()
		}()

		var offset int64
		for {
			select {
			case <-ctx.Done():
				return
			default:
			}
			updates, err := b.getUpdates(ctx, offset)
			if err != nil {
				if ctx.Err() != nil {
					return
				}
				b.setLastError(err.Error())
				log.Printf("[telegram] getUpdates error: %v", err)
				select {
				case <-ctx.Done():
					return
				case <-time.After(5 * time.Second):
				}
				continue
			}
			b.setLastError("")
			for _, u := range updates {
				if u.UpdateID >= offset {
					offset = u.UpdateID + 1
				}
				if u.Message != nil && u.Message.Text != "" {
					b.handleMessage(ctx, u.Message)
				}
			}
		}
	}()
}

func (b *Bot) setLastError(msg string) {
	b.mu.Lock()
	b.lastError = msg
	b.mu.Unlock()
}

type tgResponse struct {
	OK          bool            `json:"ok"`
	Description string          `json:"description"`
	Result      json.RawMessage `json:"result"`
}

type tgUpdate struct {
	UpdateID int64      `json:"update_id"`
	Message  *tgMessage `json:"message"`
}

type tgMessage struct {
	MessageID int64   `json:"message_id"`
	Chat      tgChat  `json:"chat"`
	From      *tgUser `json:"from"`
	Text      string  `json:"text"`
}

type tgChat struct {
	ID        int64  `json:"id"`
	Type      string `json:"type"`
	Username  string `json:"username"`
	FirstName string `json:"first_name"`
}

type tgUser struct {
	ID        int64  `json:"id"`
	Username  string `json:"username"`
	FirstName string `json:"first_name"`
}

func (b *Bot) getUpdates(ctx context.Context, offset int64) ([]tgUpdate, error) {
	url := fmt.Sprintf("%s/bot%s/getUpdates?timeout=25&offset=%d", b.apiBase, b.token, offset)
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return nil, err
	}
	resp, err := b.client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	body, err := io.ReadAll(io.LimitReader(resp.Body, 4<<20))
	if err != nil {
		return nil, err
	}
	var tr tgResponse
	if err := json.Unmarshal(body, &tr); err != nil {
		return nil, fmt.Errorf("decode telegram response: %w", err)
	}
	if !tr.OK {
		return nil, fmt.Errorf("telegram API error: %s", tr.Description)
	}
	var updates []tgUpdate
	if err := json.Unmarshal(tr.Result, &updates); err != nil {
		return nil, err
	}
	return updates, nil
}

func (b *Bot) SendMessage(ctx context.Context, chatID int64, text string) error {
	if !b.Enabled() {
		return errors.New("telegram bot not configured")
	}
	chunks := SplitMessage(text, maxTelegramLen)
	for _, chunk := range chunks {
		payload := map[string]any{
			"chat_id":                  chatID,
			"text":                     chunk,
			"disable_web_page_preview": true,
		}
		raw, err := json.Marshal(payload)
		if err != nil {
			return err
		}
		url := fmt.Sprintf("%s/bot%s/sendMessage", b.apiBase, b.token)
		req, err := http.NewRequestWithContext(ctx, http.MethodPost, url, bytes.NewReader(raw))
		if err != nil {
			return err
		}
		req.Header.Set("Content-Type", "application/json")
		resp, err := b.client.Do(req)
		if err != nil {
			return err
		}
		body, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
		_ = resp.Body.Close()
		var tr tgResponse
		if err := json.Unmarshal(body, &tr); err != nil {
			return err
		}
		if !tr.OK {
			return fmt.Errorf("sendMessage failed: %s", tr.Description)
		}
		if len(chunks) > 1 {
			time.Sleep(50 * time.Millisecond)
		}
	}
	return nil
}

// SendDailyAlerts sends daily top signals + personal watchlist digest to all opted-in chats.
func (b *Bot) SendDailyAlerts(ctx context.Context) (sent int, failed int, err error) {
	if !b.Enabled() {
		return 0, 0, nil
	}
	snap := b.loader.Snapshot()
	if snap == nil {
		return 0, 0, errors.New("no snapshot loaded for daily alerts")
	}
	chats, err := b.store.ListTelegramAlertChats(ctx)
	if err != nil {
		return 0, 0, err
	}
	topMsg := b.formatTop(ctx, 5)
	for _, chat := range chats {
		msg := topMsg
		if wl, err := b.store.ListTelegramWatchlist(ctx, chat.ChatID); err == nil && len(wl) > 0 {
			msg += "\n\n" + b.formatWatchlist(ctx, chat.ChatID)
		}
		if sendErr := b.SendMessage(ctx, chat.ChatID, msg); sendErr != nil {
			failed++
			_ = b.store.LogAlert(ctx, chat.ChatID, "daily", snap.AsOfDate, "failed", sendErr.Error())
		} else {
			sent++
			_ = b.store.LogAlert(ctx, chat.ChatID, "daily", snap.AsOfDate, "sent", "")
		}
		time.Sleep(45 * time.Millisecond)
	}
	return sent, failed, nil
}
