package api

import (
	"errors"
	"net/http"
)

func (s *Server) handleAdminPipelineRun(w http.ResponseWriter, r *http.Request) {
	job, err := s.RunPipelineAsync(r.Context(), "admin_api")
	if err != nil {
		if errors.Is(err, ErrPipelineAlreadyRunning) {
			writeError(w, http.StatusConflict, "PIPELINE_RUNNING", "A pipeline job is already running")
			return
		}
		writeError(w, http.StatusInternalServerError, "PIPELINE_ERROR", err.Error())
		return
	}
	writeJSON(w, http.StatusAccepted, map[string]any{
		"started": true,
		"job":     job,
	})
}

func (s *Server) handleAdminModelsReload(w http.ResponseWriter, r *http.Request) {
	_ = s.loader.Reload()
	st := s.engine.Reload(r.Context())
	if snap := s.loader.Snapshot(); snap != nil && st.Status == "ready" {
		if _, err := s.engine.ScoreSnapshot(r.Context(), snap); err != nil {
			st.Detail = st.Detail + "; scoring warning: " + err.Error()
		} else {
			st = s.engine.Status()
		}
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"reloaded": true,
		"onnx":     st,
	})
}
