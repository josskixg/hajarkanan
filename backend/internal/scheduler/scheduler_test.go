package scheduler

import (
	"context"
	"testing"
	"time"
)

func TestSchedulerWIBNextRunAndGuard(t *testing.T) {
	s, err := New(true, "17:30", func(context.Context) error { return nil })
	if err != nil {
		t.Fatalf("New scheduler: %v", err)
	}
	loc := LocationWIB()

	// Friday 18:00 WIB -> next run must skip weekend to Monday 17:30 WIB.
	friEvening := time.Date(2026, 12, 18, 18, 0, 0, 0, loc)
	next := s.NextRun(friEvening)
	if next.Weekday() != time.Monday || next.Hour() != 17 || next.Minute() != 30 {
		t.Fatalf("expected Monday 17:30 WIB, got %s (%s)", next.Format(time.RFC3339), next.Weekday())
	}

	friTrigger := time.Date(2026, 12, 18, 17, 30, 0, 0, loc)
	if !s.ShouldRun(friTrigger) {
		t.Fatal("expected ShouldRun=true on Friday 17:30 WIB")
	}
	satTrigger := time.Date(2026, 12, 19, 17, 30, 0, 0, loc)
	if s.ShouldRun(satTrigger) {
		t.Fatal("expected ShouldRun=false on Saturday")
	}
}
