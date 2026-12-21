package main

import (
	"context"
	"errors"
	"log"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"syscall"
	"time"

	"hajarkanan/backend/internal/api"
	"hajarkanan/backend/internal/auth"
	"hajarkanan/backend/internal/config"
	"hajarkanan/backend/internal/db"
	"hajarkanan/backend/internal/inference"
	"hajarkanan/backend/internal/scheduler"
	"hajarkanan/backend/internal/snapshot"
	"hajarkanan/backend/internal/telegram"
)

func main() {
	// Support running from repo root or from backend/.
	cfg := config.Load(".env", filepath.Join("..", ".env"))

	store, err := db.Open(cfg.SQLitePath)
	if err != nil {
		log.Fatalf("fatal: open sqlite: %v", err)
	}
	defer func() { _ = store.Close() }()

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	_ = store.PruneExpiredSessions(ctx, time.Now().UTC())
	bootstrapAdmin(ctx, store, cfg)

	loader := snapshot.NewLoader(cfg.ExportDir)
	if err := loader.Reload(); err != nil {
		log.Printf("[snapshot] warning: %v", err)
	} else {
		log.Printf("[snapshot] loaded from %s", cfg.ExportDir)
	}

	engine := inference.NewEngine(cfg.ModelsDir, cfg.ONNXRuntimeLib, store)
	defer func() { _ = engine.Close() }()

	engStatus := engine.Reload(ctx)
	log.Printf("[onnx] status=%s detail=%q", engStatus.Status, engStatus.Detail)
	if snap := loader.Snapshot(); snap != nil && engStatus.Status == "ready" {
		scored, err := engine.ScoreSnapshot(ctx, snap)
		if err != nil {
			log.Printf("[onnx] initial scoring warning: %v", err)
		} else {
			log.Printf("[onnx] scored %d symbols for %s", len(scored), snap.AsOfDate)
		}
	}

	srv := api.NewServer(cfg, store, loader, engine, nil, nil)

	bot := telegram.NewBot(
		cfg.TelegramBotToken,
		cfg.TelegramBotUsername,
		cfg.TelegramAdminChatIDs,
		store,
		loader,
		engine,
		telegram.AdminCallbacks{
			RunDaily: srv.RunPipelineAsync,
			ReloadModels: func(rctx context.Context) inference.EngineStatus {
				_ = loader.Reload()
				st := engine.Reload(rctx)
				if snap := loader.Snapshot(); snap != nil && st.Status == "ready" {
					_, _ = engine.ScoreSnapshot(rctx, snap)
					st = engine.Status()
				}
				return st
			},
		},
	)
	srv.SetBot(bot)
	if bot.Enabled() {
		log.Printf("[telegram] starting long-polling bot @%s", bot.Username())
		bot.Start(ctx)
	} else {
		log.Printf("[telegram] disabled (TELEGRAM_BOT_TOKEN not set)")
	}

	sched, err := scheduler.New(cfg.SchedulerEnabled, cfg.SchedulerTimeWIB, func(sctx context.Context) error {
		return srv.RunPipelineSync(sctx, "scheduler")
	})
	if err != nil {
		log.Fatalf("fatal: scheduler config: %v", err)
	}
	srv.SetScheduler(sched)
	if cfg.SchedulerEnabled {
		log.Printf("[scheduler] enabled at %s WIB (Mon-Fri)", cfg.SchedulerTimeWIB)
		sched.Start(ctx)
	} else {
		log.Printf("[scheduler] disabled (SCHEDULER_ENABLED=false)")
	}

	httpServer := &http.Server{
		Addr:              cfg.ListenAddr(),
		Handler:           srv.Handler(),
		ReadHeaderTimeout: 10 * time.Second,
		ReadTimeout:       30 * time.Second,
		WriteTimeout:      60 * time.Second,
		IdleTimeout:       120 * time.Second,
	}

	go func() {
		log.Printf("[api] listening on http://%s", cfg.ListenAddr())
		if err := httpServer.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			log.Fatalf("fatal: http server: %v", err)
		}
	}()

	<-ctx.Done()
	log.Printf("[shutdown] signal received, stopping HTTP server...")
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	if err := httpServer.Shutdown(shutdownCtx); err != nil {
		log.Printf("[shutdown] http shutdown error: %v", err)
	}
	log.Printf("[shutdown] clean exit")
}

func bootstrapAdmin(ctx context.Context, store *db.DB, cfg config.Config) {
	if cfg.AdminEmail == "" || cfg.AdminPassword == "" {
		return
	}
	hasAdmin, err := store.HasAdminUser(ctx)
	if err != nil {
		log.Printf("[bootstrap] check admin error: %v", err)
		return
	}
	if hasAdmin {
		return
	}
	hash, err := auth.HashPassword(cfg.AdminPassword)
	if err != nil {
		log.Printf("[bootstrap] skip admin creation: %v", err)
		return
	}
	if _, err := store.CreateUser(ctx, cfg.AdminEmail, hash, "Admin", "admin"); err != nil {
		log.Printf("[bootstrap] create admin failed: %v", err)
		return
	}
	log.Printf("[bootstrap] created admin user %s", cfg.AdminEmail)
}
