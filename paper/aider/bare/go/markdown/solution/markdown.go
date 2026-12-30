package markdown

import (
	"fmt"
	"strings"
)

// Render translates markdown to HTML
func Render(markdown string) string {
	lines := strings.Split(markdown, "\n")
	var builder strings.Builder
	inList := false

	for i := 0; i < len(lines); i++ {
		line := lines[i]

		// Check for header
		headerLevel := 0
		for strings.HasPrefix(line, "#") {
			headerLevel++
			line = line[1:]
		}
		
		if headerLevel > 0 && headerLevel <= 6 {
			if inList {
				builder.WriteString("</ul>")
				inList = false
			}
			// Trim the space after the hashes
			content := strings.TrimPrefix(line, " ")
			builder.WriteString(fmt.Sprintf("<h%d>", headerLevel))
			builder.WriteString(formatInline(content))
			builder.WriteString(fmt.Sprintf("</h%d>", headerLevel))
			continue
		}

		// Check for list item
		if strings.HasPrefix(line, "* ") {
			if !inList {
				builder.WriteString("<ul>")
				inList = true
			}
			builder.WriteString("<li>")
			builder.WriteString(formatInline(line[2:]))
			builder.WriteString("</li>")
			continue
		}

		// Close list if we were in one and hit a non-list item
		if inList {
			builder.WriteString("</ul>")
			inList = false
		}

		// Paragraph
		if strings.TrimSpace(line) != "" {
			builder.WriteString("<p>")
			builder.WriteString(formatInline(line))
			builder.WriteString("</p>")
		}
	}

	if inList {
		builder.WriteString("</ul>")
	}

	return builder.String()
}

// formatInline handles bold and italic formatting within a line
func formatInline(line string) string {
	// Replace bold first to avoid conflicts with italic
	line = strings.ReplaceAll(line, "__", "<strong>")
	line = strings.ReplaceAll(line, "__", "</strong>")
	
	// Replace italic
	line = strings.ReplaceAll(line, "_", "<em>")
	line = strings.ReplaceAll(line, "_", "</em>")
	
	return line
}
