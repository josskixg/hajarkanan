package telegram

import "strings"

type ParsedCommand struct {
	Name string
	Arg  string
}

// ParseCommand strips optional @BotName suffix and splits "/cmd args".
func ParseCommand(text string) (ParsedCommand, bool) {
	trimmed := strings.TrimSpace(text)
	if !strings.HasPrefix(trimmed, "/") {
		return ParsedCommand{}, false
	}
	parts := strings.SplitN(trimmed, " ", 2)
	cmd := strings.TrimPrefix(parts[0], "/")
	if idx := strings.IndexByte(cmd, '@'); idx >= 0 {
		cmd = cmd[:idx]
	}
	cmd = strings.ToLower(strings.TrimSpace(cmd))
	if cmd == "" {
		return ParsedCommand{}, false
	}
	arg := ""
	if len(parts) == 2 {
		arg = strings.TrimSpace(parts[1])
	}
	return ParsedCommand{Name: cmd, Arg: arg}, true
}

func IsAdminCommand(name string) bool {
	switch name {
	case "run_daily", "reload_models", "broadcast":
		return true
	default:
		return false
	}
}

func IsAdminChat(chatID int64, allowlist map[int64]bool) bool {
	if len(allowlist) == 0 {
		return false
	}
	return allowlist[chatID]
}

// SplitMessage breaks text into chunks <= 4096 UTF-8 runes respecting line breaks.
func SplitMessage(text string, limit int) []string {
	if limit <= 0 {
		limit = 4000
	}
	if len([]rune(text)) <= limit {
		return []string{text}
	}
	var chunks []string
	var cur strings.Builder
	curLen := 0
	lines := strings.Split(text, "\n")
	for _, line := range lines {
		lineRunes := []rune(line)
		addLen := len(lineRunes)
		if curLen > 0 {
			addLen++
		}
		if curLen > 0 && curLen+addLen > limit {
			chunks = append(chunks, cur.String())
			cur.Reset()
			curLen = 0
		}
		if len(lineRunes) > limit {
			for len(lineRunes) > limit {
				chunks = append(chunks, string(lineRunes[:limit]))
				lineRunes = lineRunes[limit:]
			}
			cur.WriteString(string(lineRunes))
			curLen = len(lineRunes)
			continue
		}
		if curLen > 0 {
			cur.WriteByte('\n')
			curLen++
		}
		cur.WriteString(line)
		curLen += len(lineRunes)
	}
	if curLen > 0 {
		chunks = append(chunks, cur.String())
	}
	return chunks
}
