package scheduler

import (
	"context"
	"fmt"
	"log"
	"strconv"
	"strings"
	"sync"
	"time"
	_ "time/tzdata"
)

const DefaultTimeWIB = "17:30"

// LocationWIB returns Asia/Jakarta, falling back to fixed UTC+7 if tzdata is missing.
func LocationWIB() *time.Location {
	loc, err := time.LoadLocation("Asia/Jakarta")
	if err != nil {
		return time.FixedZone("WIB", 7*3600)
	}
	return loc
}

func ParseHHMM(raw string) (hour, min int, err error) {
	s := strings.TrimSpace(raw)
	if s == "" {
		s = DefaultTimeWIB
	}
	parts := strings.Split(s, ":")
	if len(parts) != 2 {
		return 0, 0, fmt.Errorf("invalid WIB time %q (expected HH:MM)", raw)
	}
	h, err := strconv.Atoi(parts[0])
	if err != nil || h < 0 || h > 23 {
		return 0, 0, fmt.Errorf("invalid hour in %q", raw)
	}
	m, err := strconv.Atoi(parts[1])
	if err != nil || m < 0 || m > 59 {
		return 0, 0, fmt.Errorf("invalid minute in %q", raw)
	}
	return h, m, nil
}

type Status struct {
	Enabled    bool   `json:"enabled"`
	TimeWIB    string `json:"time_wib"`
	Timezone   string `json:"timezone"`
	NextRunWIB string `json:"next_run_wib,omitempty"`
	LastRunWIB string `json:"last_run_wib,omitempty"`
	LastDate   string `json:"last_date,omitempty"`
	LastError  string `json:"last_error,omitempty"`
	Running    bool   `json:"running"`
}

type Scheduler struct {
	enabled bool
	timeWIB string
	hour    int
	minute  int
	loc     *time.Location
	job     func(ctx context.Context) error

	mu         sync.RWMutex
	lastRunWIB string
	lastDate   string
	lastError  string
	running    bool
}

func New(enabled bool, timeWIB string, job func(ctx context.Context) error) (*Scheduler, error) {
	if strings.TrimSpace(timeWIB) == "" {
		timeWIB = DefaultTimeWIB
	}
	h, m, err := ParseHHMM(timeWIB)
	if err != nil {
		return nil, err
	}
	return &Scheduler{
		enabled: enabled,
		timeWIB: fmt.Sprintf("%02d:%02d", h, m),
		hour:    h,
		minute:  m,
		loc:     LocationWIB(),
		job:     job,
	}, nil
}

// NextRun computes the next Mon-Fri run strictly after now in Asia/Jakarta.
func (s *Scheduler) NextRun(now time.Time) time.Time {
	inWIB := now.In(s.loc)
	candidate := time.Date(inWIB.Year(), inWIB.Month(), inWIB.Day(), s.hour, s.minute, 0, 0, s.loc)
	if !candidate.After(inWIB) {
		candidate = candidate.AddDate(0, 0, 1)
	}
	for candidate.Weekday() == time.Saturday || candidate.Weekday() == time.Sunday {
		candidate = candidate.AddDate(0, 0, 1)
	}
	return candidate
}

// ShouldRun reports whether now matches the Mon-Fri window and hasn't already run today.
func (s *Scheduler) ShouldRun(now time.Time) bool {
	if !s.enabled || s.job == nil {
		return false
	}
	inWIB := now.In(s.loc)
	if inWIB.Weekday() == time.Saturday || inWIB.Weekday() == time.Sunday {
		return false
	}
	if inWIB.Hour() != s.hour || inWIB.Minute() != s.minute {
		return false
	}
	today := inWIB.Format("2006-01-02")
	s.mu.RLock()
	already := s.lastDate == today || s.running
	s.mu.RUnlock()
	return !already
}

func (s *Scheduler) Start(ctx context.Context) {
	if !s.enabled {
		return
	}
	go func() {
		ticker := time.NewTicker(20 * time.Second)
		defer ticker.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case now := <-ticker.C:
				if s.ShouldRun(now) {
					s.execute(ctx, now.In(s.loc))
				}
			}
		}
	}()
}

func (s *Scheduler) execute(ctx context.Context, nowWIB time.Time) {
	today := nowWIB.Format("2006-01-02")
	s.mu.Lock()
	if s.lastDate == today || s.running {
		s.mu.Unlock()
		return
	}
	s.running = true
	s.lastDate = today
	s.lastRunWIB = nowWIB.Format(time.RFC3339)
	s.lastError = ""
	s.mu.Unlock()

	log.Printf("[scheduler] triggering daily pipeline at %s WIB", nowWIB.Format("2006-01-02 15:04:05"))
	err := s.job(ctx)
	s.mu.Lock()
	s.running = false
	if err != nil {
		s.lastError = err.Error()
		log.Printf("[scheduler] daily pipeline failed: %v", err)
	}
	s.mu.Unlock()
}

func (s *Scheduler) Status() Status {
	s.mu.RLock()
	defer s.mu.RUnlock()
	st := Status{
		Enabled:    s.enabled,
		TimeWIB:    s.timeWIB,
		Timezone:   "Asia/Jakarta",
		LastRunWIB: s.lastRunWIB,
		LastDate:   s.lastDate,
		LastError:  s.lastError,
		Running:    s.running,
	}
	if s.enabled {
		st.NextRunWIB = s.NextRun(time.Now()).Format(time.RFC3339)
	}
	return st
}
