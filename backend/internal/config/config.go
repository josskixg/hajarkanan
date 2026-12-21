package config

import (
	"bufio"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

type Config struct {
	DataDir string

	APIHost            string
	APIPort            int
	SQLitePath         string
	CookieSecure       bool
	CORSAllowedOrigins []string
	SessionTTL         time.Duration
	AdminEmail         string
	AdminPassword      string

	ONNXRuntimeLib string
	ModelsDir      string
	ExportDir      string

	SchedulerEnabled bool
	SchedulerTimeWIB string
	PythonDailyCmd   string

	TelegramBotToken      string
	TelegramBotUsername   string
	TelegramAdminChatIDs  map[int64]bool
}

// Load reads an optional .env file (without overriding existing OS env vars)
// and parses all backend settings with portable Windows/Linux defaults.
func Load(envPaths ...string) Config {
	for _, p := range envPaths {
		if p != "" {
			_ = loadDotEnv(p)
		}
	}

	dataDir := filepath.Clean(getEnv("DATA_DIR", "./data"))
	port := getEnvInt("API_PORT", 8080)
	if port < 1 || port > 65535 {
		port = 8080
	}
	ttlHours := getEnvInt("SESSION_TTL_HOURS", 168)
	if ttlHours < 1 {
		ttlHours = 168
	}

	return Config{
		DataDir:            dataDir,
		APIHost:            getEnv("API_HOST", "0.0.0.0"),
		APIPort:            port,
		SQLitePath:         filepath.Clean(getEnv("SQLITE_PATH", filepath.Join(dataDir, "sqlite", "app.db"))),
		CookieSecure:       getEnvBool("COOKIE_SECURE", false),
		CORSAllowedOrigins: splitCSV(getEnv("CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")),
		SessionTTL:         time.Duration(ttlHours) * time.Hour,
		AdminEmail:         strings.TrimSpace(getEnv("ADMIN_EMAIL", "")),
		AdminPassword:      getEnv("ADMIN_PASSWORD", ""),

		ONNXRuntimeLib: strings.TrimSpace(getEnv("ONNX_RUNTIME_LIB", "")),
		ModelsDir:      filepath.Clean(getEnv("MODELS_DIR", filepath.Join(dataDir, "models"))),
		ExportDir:      filepath.Clean(getEnv("EXPORT_DIR", filepath.Join(dataDir, "export"))),

		SchedulerEnabled: getEnvBool("SCHEDULER_ENABLED", false),
		SchedulerTimeWIB: strings.TrimSpace(getEnv("SCHEDULER_TIME_WIB", "17:30")),
		PythonDailyCmd:   strings.TrimSpace(getEnv("PYTHON_DAILY_CMD", "uv run --directory ml hajarkanan-ml daily")),

		TelegramBotToken:     strings.TrimSpace(getEnv("TELEGRAM_BOT_TOKEN", "")),
		TelegramBotUsername:  strings.TrimPrefix(strings.TrimSpace(getEnv("TELEGRAM_BOT_USERNAME", "")), "@"),
		TelegramAdminChatIDs: parseInt64Set(getEnv("TELEGRAM_ADMIN_CHAT_IDS", "")),
	}
}

func (c Config) ListenAddr() string {
	return c.APIHost + ":" + strconv.Itoa(c.APIPort)
}

func loadDotEnv(path string) error {
	f, err := os.Open(path)
	if err != nil {
		return err
	}
	defer f.Close()

	scanner := bufio.NewScanner(f)
	for scanner.Scan() {
		line := strings.TrimSpace(scanner.Text())
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		if strings.HasPrefix(line, "export ") {
			line = strings.TrimSpace(strings.TrimPrefix(line, "export "))
		}
		idx := strings.IndexByte(line, '=')
		if idx <= 0 {
			continue
		}
		key := strings.TrimSpace(line[:idx])
		val := strings.TrimSpace(line[idx+1:])
		if len(val) >= 2 && ((val[0] == '"' && val[len(val)-1] == '"') || (val[0] == '\'' && val[len(val)-1] == '\'')) {
			val = val[1 : len(val)-1]
		}
		if _, exists := os.LookupEnv(key); !exists {
			_ = os.Setenv(key, val)
		}
	}
	return scanner.Err()
}

func getEnv(key, fallback string) string {
	if v, ok := os.LookupEnv(key); ok {
		return v
	}
	return fallback
}

func getEnvInt(key string, fallback int) int {
	v := strings.TrimSpace(getEnv(key, ""))
	if v == "" {
		return fallback
	}
	n, err := strconv.Atoi(v)
	if err != nil {
		return fallback
	}
	return n
}

func getEnvBool(key string, fallback bool) bool {
	v := strings.ToLower(strings.TrimSpace(getEnv(key, "")))
	switch v {
	case "1", "true", "yes", "on":
		return true
	case "0", "false", "no", "off":
		return false
	default:
		return fallback
	}
}

func splitCSV(raw string) []string {
	parts := strings.Split(raw, ",")
	out := make([]string, 0, len(parts))
	for _, p := range parts {
		s := strings.TrimSpace(p)
		if s != "" {
			out = append(out, strings.TrimRight(s, "/"))
		}
	}
	return out
}

func parseInt64Set(raw string) map[int64]bool {
	out := make(map[int64]bool)
	for _, p := range splitCSV(raw) {
		id, err := strconv.ParseInt(p, 10, 64)
		if err == nil && id != 0 {
			out[id] = true
		}
	}
	return out
}
