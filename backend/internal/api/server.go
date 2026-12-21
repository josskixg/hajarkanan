package api

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"log"
	"net/http"
	"os/exec"
	"strings"
	"sync"
	"time"

	"hajarkanan/backend/internal/config"
	"hajarkanan/backend/internal/db"
	"hajarkanan/backend/internal/inference"
	"hajarkanan/backend/internal/scheduler"
	"hajarkanan/backend/internal/snapshot"
	"hajarkanan/backend/internal/telegram"
)

type Server struct {
	cfg            config.Config
	store          *db.DB
	loader         *snapshot.Loader
	engine         *inference.Engine
	scheduler      *scheduler.Scheduler
	bot            *telegram.Bot
	allowedOrigins map[string]bool
	loginLimiter   *ipRateLimiter
	regLimiter     *ipRateLimiter

	pipeMu      sync.Mutex
	pipeRunning bool
}

func NewServer(
	cfg config.Config,
	store *db.DB,
	loader *snapshot.Loader,
	engine *inference.Engine,
	sched *scheduler.Scheduler,
	bot *telegram.Bot,
) *Server {
	origins := make(map[string]bool, len(cfg.CORSAllowedOrigins))
	for _, o := range cfg.CORSAllowedOrigins {
		clean := strings.TrimRight(strings.TrimSpace(o), "/")
		if clean != "" {
			origins[clean] = true
		}
	}
	return &Server{
		cfg:            cfg,
		store:          store,
		loader:         loader,
		engine:         engine,
		scheduler:      sched,
		bot:            bot,
		allowedOrigins: origins,
		loginLimiter:   newIPRateLimiter(15, time.Minute),
		regLimiter:     newIPRateLimiter(8, time.Minute),
	}
}

func (s *Server) SetBot(bot *telegram.Bot) {
	s.bot = bot
}

func (s *Server) SetScheduler(sched *scheduler.Scheduler) {
	s.scheduler = sched
}

func (s *Server) Handler() http.Handler {
	mux := http.NewServeMux()

	// Public
	mux.HandleFunc("GET /api/v1/health", s.handleHealth)
	mux.HandleFunc("GET /api/v1/public/overview", s.handlePublicOverview)
	mux.HandleFunc("POST /api/v1/auth/register", s.handleRegister)
	mux.HandleFunc("POST /api/v1/auth/login", s.handleLogin)
	mux.HandleFunc("POST /api/v1/auth/logout", s.handleLogout)
	mux.HandleFunc("GET /api/v1/auth/me", s.requireAuth(s.handleMe))

	// Authenticated
	mux.HandleFunc("GET /api/v1/screener", s.requireAuth(s.handleScreener))
	mux.HandleFunc("GET /api/v1/stocks/{symbol}", s.requireAuth(s.handleStockDetail))
	mux.HandleFunc("GET /api/v1/models/leaderboard", s.requireAuth(s.handleLeaderboard))
	mux.HandleFunc("GET /api/v1/status", s.requireAuth(s.handleStatus))
	mux.HandleFunc("GET /api/v1/watchlist", s.requireAuth(s.handleWatchlistGet))
	mux.HandleFunc("POST /api/v1/watchlist", s.requireAuth(s.handleWatchlistPost))
	mux.HandleFunc("DELETE /api/v1/watchlist/{symbol}", s.requireAuth(s.handleWatchlistDelete))
	mux.HandleFunc("GET /api/v1/telegram/link", s.requireAuth(s.handleTelegramLinkGet))
	mux.HandleFunc("POST /api/v1/telegram/pairing-code", s.requireAuth(s.handleTelegramPairingCode))
	mux.HandleFunc("DELETE /api/v1/telegram/link", s.requireAuth(s.handleTelegramLinkDelete))
	mux.HandleFunc("PATCH /api/v1/telegram/preferences", s.requireAuth(s.handleTelegramPreferences))

	// Admin
	mux.HandleFunc("POST /api/v1/admin/pipeline/run", s.requireAdmin(s.handleAdminPipelineRun))
	mux.HandleFunc("POST /api/v1/admin/models/reload", s.requireAdmin(s.handleAdminModelsReload))

	return s.withMiddleware(mux)
}

var ErrPipelineAlreadyRunning = errors.New("pipeline job is already running")

// RunPipelineAsync starts PYTHON_DAILY_CMD without invoking a shell, updates
// pipeline_jobs in SQLite, reloads the snapshot, runs ONNX scoring, and sends
// Telegram alerts if configured.
func (s *Server) RunPipelineAsync(parentCtx context.Context, trigger string) (*db.PipelineJob, error) {
	args, err := splitCommandArgs(s.cfg.PythonDailyCmd)
	if err != nil || len(args) == 0 {
		return nil, fmt.Errorf("invalid PYTHON_DAILY_CMD: %q", s.cfg.PythonDailyCmd)
	}

	s.pipeMu.Lock()
	if s.pipeRunning {
		s.pipeMu.Unlock()
		return nil, ErrPipelineAlreadyRunning
	}
	s.pipeRunning = true
	s.pipeMu.Unlock()

	job, err := s.store.CreatePipelineJob(parentCtx, trigger, strings.Join(args, " "))
	if err != nil {
		s.pipeMu.Lock()
		s.pipeRunning = false
		s.pipeMu.Unlock()
		return nil, err
	}

	go func(jobID int64) {
		defer func() {
			s.pipeMu.Lock()
			s.pipeRunning = false
			s.pipeMu.Unlock()
		}()

		ctx, cancel := context.WithTimeout(context.Background(), 30*time.Minute)
		defer cancel()

		var buf bytes.Buffer
		cmd := exec.CommandContext(ctx, args[0], args[1:]...)
		cmd.Stdout = &buf
		cmd.Stderr = &buf

		runErr := cmd.Run()
		if runErr != nil {
			log.Printf("[pipeline] job #%d failed: %v", jobID, runErr)
			_ = s.store.FinishPipelineJob(context.Background(), jobID, "failed", buf.String(), runErr.Error())
			return
		}

		if err := s.loader.Reload(); err != nil {
			msg := "snapshot reload failed: " + err.Error()
			log.Printf("[pipeline] job #%d: %s", jobID, msg)
			_ = s.store.FinishPipelineJob(context.Background(), jobID, "failed", buf.String(), msg)
			return
		}

		if snap := s.loader.Snapshot(); snap != nil && s.engine.Status().Status == "ready" {
			if _, err := s.engine.ScoreSnapshot(ctx, snap); err != nil {
				fmt.Fprintf(&buf, "\n[inference warning] %v\n", err)
			}
		}

		if s.bot != nil && s.bot.Enabled() {
			sent, failed, alertErr := s.bot.SendDailyAlerts(ctx)
			if alertErr != nil {
				fmt.Fprintf(&buf, "\n[telegram warning] %v\n", alertErr)
			} else {
				fmt.Fprintf(&buf, "\n[telegram] alerts sent=%d failed=%d\n", sent, failed)
			}
		}

		_ = s.store.FinishPipelineJob(context.Background(), jobID, "succeeded", buf.String(), "")
		log.Printf("[pipeline] job #%d succeeded", jobID)
	}(job.ID)

	return job, nil
}

// RunPipelineSync executes the same pipeline flow synchronously for the scheduler.
func (s *Server) RunPipelineSync(ctx context.Context, trigger string) error {
	job, err := s.RunPipelineAsync(ctx, trigger)
	if err != nil {
		return err
	}
	for {
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(2 * time.Second):
			latest, err := s.store.GetLatestPipelineJob(ctx)
			if err == nil && latest.ID == job.ID && latest.Status != "running" {
				if latest.Status == "failed" {
					return errors.New(latest.ErrorMessage)
				}
				return nil
			}
		}
	}
}

// splitCommandArgs splits a command line into argv tokens supporting quotes,
// without passing anything through sh/cmd.
func splitCommandArgs(raw string) ([]string, error) {
	var args []string
	var cur strings.Builder
	var quote byte
	inToken := false

	for i := 0; i < len(raw); i++ {
		c := raw[i]
		if quote != 0 {
			if c == quote {
				quote = 0
			} else {
				cur.WriteByte(c)
			}
			continue
		}
		switch c {
		case '\'', '"':
			quote = c
			inToken = true
		case ' ', '\t', '\r', '\n':
			if inToken {
				args = append(args, cur.String())
				cur.Reset()
				inToken = false
			}
		default:
			cur.WriteByte(c)
			inToken = true
		}
	}
	if quote != 0 {
		return nil, errors.New("unclosed quote in command")
	}
	if inToken {
		args = append(args, cur.String())
	}
	return args, nil
}
