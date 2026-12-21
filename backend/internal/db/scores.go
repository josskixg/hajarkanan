package db

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"time"
)

// ---------- Daily Scores ----------

func (d *DB) SaveDailyScores(ctx context.Context, scores []DailyScore) error {
	if len(scores) == 0 {
		return nil
	}
	tx, err := d.sql.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback() }()

	stmt, err := tx.PrepareContext(ctx,
		`INSERT INTO scores_daily (as_of_date, symbol, score_composite, signal_label, anomaly_flag, scores_json, close_price, value_idr, change_pct, in_liquid_universe, computed_at)
		 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
		 ON CONFLICT(as_of_date, symbol) DO UPDATE SET
			score_composite = excluded.score_composite,
			signal_label = excluded.signal_label,
			anomaly_flag = excluded.anomaly_flag,
			scores_json = excluded.scores_json,
			close_price = excluded.close_price,
			value_idr = excluded.value_idr,
			change_pct = excluded.change_pct,
			in_liquid_universe = excluded.in_liquid_universe,
			computed_at = excluded.computed_at`,
	)
	if err != nil {
		return err
	}
	defer stmt.Close()

	for _, s := range scores {
		scoresJSON, err := json.Marshal(s.Scores)
		if err != nil {
			scoresJSON = []byte("{}")
		}
		anom := 0
		if s.AnomalyFlag {
			anom = 1
		}
		liq := 0
		if s.InLiquidUniverse {
			liq = 1
		}
		computed := s.ComputedAt
		if computed.IsZero() {
			computed = time.Now().UTC()
		}
		if _, err := stmt.ExecContext(ctx,
			s.AsOfDate, s.Symbol, s.ScoreComposite, s.SignalLabel, anom, string(scoresJSON),
			s.ClosePrice, s.ValueIDR, s.ChangePct, liq, formatTime(computed),
		); err != nil {
			return fmt.Errorf("upsert score %s/%s: %w", s.AsOfDate, s.Symbol, err)
		}
	}
	return tx.Commit()
}

func (d *DB) ListDailyScoresByDate(ctx context.Context, asOfDate string) (map[string]DailyScore, error) {
	rows, err := d.sql.QueryContext(ctx,
		`SELECT as_of_date, symbol, score_composite, signal_label, anomaly_flag, scores_json, close_price, value_idr, change_pct, in_liquid_universe, computed_at
		 FROM scores_daily WHERE as_of_date = ?`,
		asOfDate,
	)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make(map[string]DailyScore)
	for rows.Next() {
		var s DailyScore
		var anom, liq int
		var scoresJSON, computed string
		var closeP, valIDR, chgPct sql.NullFloat64
		if err := rows.Scan(&s.AsOfDate, &s.Symbol, &s.ScoreComposite, &s.SignalLabel, &anom, &scoresJSON, &closeP, &valIDR, &chgPct, &liq, &computed); err != nil {
			return nil, err
		}
		s.AnomalyFlag = anom != 0
		s.InLiquidUniverse = liq != 0
		if closeP.Valid {
			s.ClosePrice = closeP.Float64
		}
		if valIDR.Valid {
			s.ValueIDR = valIDR.Float64
		}
		if chgPct.Valid {
			s.ChangePct = chgPct.Float64
		}
		s.Scores = make(map[string]float64)
		_ = json.Unmarshal([]byte(scoresJSON), &s.Scores)
		s.ComputedAt = parseTime(computed)
		out[s.Symbol] = s
	}
	return out, rows.Err()
}

func (d *DB) ListScoreDates(ctx context.Context) ([]string, error) {
	rows, err := d.sql.QueryContext(ctx, `SELECT DISTINCT as_of_date FROM scores_daily ORDER BY as_of_date DESC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make([]string, 0)
	for rows.Next() {
		var dt string
		if err := rows.Scan(&dt); err != nil {
			return nil, err
		}
		out = append(out, dt)
	}
	return out, rows.Err()
}

// ---------- Alert Logs ----------

func (d *DB) LogAlert(ctx context.Context, chatID int64, alertType, asOfDate, status, errDetail string) error {
	_, err := d.sql.ExecContext(ctx,
		`INSERT INTO alert_logs (chat_id, alert_type, as_of_date, status, error_detail, sent_at)
		 VALUES (?, ?, ?, ?, ?, ?)`,
		chatID, alertType, asOfDate, status, errDetail, formatTime(time.Now().UTC()),
	)
	return err
}

func (d *DB) CountAlertsSent(ctx context.Context, asOfDate, alertType string) (int, error) {
	var n int
	err := d.sql.QueryRowContext(ctx,
		`SELECT COUNT(1) FROM alert_logs WHERE as_of_date = ? AND alert_type = ? AND status = 'sent'`,
		asOfDate, alertType,
	).Scan(&n)
	return n, err
}

// ---------- Model Runs ----------

func (d *DB) RecordModelRun(ctx context.Context, run ModelRun) error {
	parity := 0
	if run.ParityOK {
		parity = 1
	}
	loaded := run.LoadedAt
	if loaded.IsZero() {
		loaded = time.Now().UTC()
	}
	_, err := d.sql.ExecContext(ctx,
		`INSERT INTO model_runs (model_id, version, status, max_abs_diff, parity_ok, detail, loaded_at)
		 VALUES (?, ?, ?, ?, ?, ?, ?)`,
		run.ModelID, run.Version, run.Status, run.MaxAbsDiff, parity, run.Detail, formatTime(loaded),
	)
	return err
}

// ---------- Pipeline Jobs ----------

func (d *DB) CreatePipelineJob(ctx context.Context, triggerSource, command string) (*PipelineJob, error) {
	now := time.Now().UTC()
	res, err := d.sql.ExecContext(ctx,
		`INSERT INTO pipeline_jobs (trigger_source, status, command, started_at) VALUES (?, 'running', ?, ?)`,
		triggerSource, command, formatTime(now),
	)
	if err != nil {
		return nil, err
	}
	id, err := res.LastInsertId()
	if err != nil {
		return nil, err
	}
	return &PipelineJob{
		ID:            id,
		TriggerSource: triggerSource,
		Status:        "running",
		Command:       command,
		StartedAt:     now,
	}, nil
}

func (d *DB) FinishPipelineJob(ctx context.Context, id int64, status, outputTail, errMsg string) error {
	if len(outputTail) > 4000 {
		outputTail = outputTail[len(outputTail)-4000:]
	}
	now := time.Now().UTC()
	_, err := d.sql.ExecContext(ctx,
		`UPDATE pipeline_jobs SET status = ?, output_tail = ?, error_message = ?, finished_at = ? WHERE id = ?`,
		status, outputTail, errMsg, formatTime(now), id,
	)
	return err
}

func (d *DB) GetLatestPipelineJob(ctx context.Context) (*PipelineJob, error) {
	var j PipelineJob
	var started string
	var finished sql.NullString
	err := d.sql.QueryRowContext(ctx,
		`SELECT id, trigger_source, status, command, output_tail, error_message, started_at, finished_at
		 FROM pipeline_jobs ORDER BY id DESC LIMIT 1`,
	).Scan(&j.ID, &j.TriggerSource, &j.Status, &j.Command, &j.OutputTail, &j.ErrorMessage, &started, &finished)
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	j.StartedAt = parseTime(started)
	if finished.Valid && finished.String != "" {
		t := parseTime(finished.String)
		j.FinishedAt = &t
	}
	return &j, nil
}
