package ledger

import (
	"errors"
	"fmt"
	"sort"
	"strings"
)

type Entry struct {
	Date        string // "Y-m-d"
	Description string
	Change      int // in cents
}

func FormatLedger(currency string, locale string, entries []Entry) (string, error) {
	// Validate currency
	if currency != "EUR" && currency != "USD" {
		return "", errors.New("invalid currency")
	}

	// Validate locale
	if locale != "en-US" && locale != "nl-NL" {
		return "", errors.New("invalid locale")
	}

	// Copy and sort entries
	entriesCopy := make([]Entry, len(entries))
	copy(entriesCopy, entries)
	sort.Slice(entriesCopy, func(i, j int) bool {
		return lessEntry(entriesCopy[i], entriesCopy[j])
	})

	// Build header
	header, err := buildHeader(locale)
	if err != nil {
		return "", err
	}

	// Build rows
	var sb strings.Builder
	sb.WriteString(header)

	for _, e := range entriesCopy {
		row, err := formatEntry(e, currency, locale)
		if err != nil {
			return "", err
		}
		sb.WriteString(row)
	}

	return sb.String(), nil
}

func lessEntry(a, b Entry) bool {
	if a.Date == b.Date {
		if a.Description == b.Description {
			return a.Change < b.Change
		}
		return a.Description < b.Description
	}
	return a.Date < b.Date
}

func buildHeader(locale string) (string, error) {
	var dateStr, descStr, changeStr string
	
	if locale == "nl-NL" {
		dateStr = "Datum"
		descStr = "Omschrijving"
		changeStr = "Verandering"
	} else {
		dateStr = "Date"
		descStr = "Description"
		changeStr = "Change"
	}

	var sb strings.Builder
	sb.WriteString(dateStr)
	sb.WriteString(strings.Repeat(" ", 10-len(dateStr)))
	sb.WriteString(" | ")
	sb.WriteString(descStr)
	sb.WriteString(strings.Repeat(" ", 25-len(descStr)))
	sb.WriteString(" | ")
	sb.WriteString(changeStr)
	sb.WriteString("\n")
	
	return sb.String(), nil
}

func formatEntry(e Entry, currency string, locale string) (string, error) {
	// Validate Date
	if len(e.Date) != 10 || e.Date[4] != '-' || e.Date[7] != '-' {
		return "", errors.New("invalid date format")
	}

	// Format Date
	var formattedDate string
	if locale == "nl-NL" {
		// DD-MM-YYYY
		formattedDate = fmt.Sprintf("%s-%s-%s", e.Date[8:10], e.Date[5:7], e.Date[0:4])
	} else {
		// MM/DD/YYYY
		formattedDate = fmt.Sprintf("%s/%s/%s", e.Date[5:7], e.Date[8:10], e.Date[0:4])
	}

	// Format Description
	desc := e.Description
	if len(desc) > 25 {
		desc = desc[:22] + "..."
	} else {
		desc += strings.Repeat(" ", 25-len(desc))
	}

	// Format Change
	changeStr, err := formatCurrency(e.Change, currency, locale)
	if err != nil {
		return "", err
	}

	// Construct row
	var sb strings.Builder
	sb.WriteString(formattedDate)
	sb.WriteString(strings.Repeat(" ", 10-len(formattedDate)))
	sb.WriteString(" | ")
	sb.WriteString(desc)
	sb.WriteString(" | ")
	sb.WriteString(changeStr)
	sb.WriteString("\n")

	return sb.String(), nil
}

func formatCurrency(amount int, currency string, locale string) (string, error) {
	negative := false
	if amount < 0 {
		negative = true
		amount = -amount
	}

	// Determine symbol
	var symbol string
	if currency == "EUR" {
		symbol = "€"
	} else if currency == "USD" {
		symbol = "$"
	} else {
		return "", errors.New("invalid currency")
	}

	// Convert cents to string with separators
	centsStr := fmt.Sprintf("%d", amount)
	
	// Add leading zeros for cents part if needed
	var wholePart, centsPart string
	if len(centsStr) > 2 {
		wholePart = centsStr[:len(centsStr)-2]
		centsPart = centsStr[len(centsStr)-2:]
	} else {
		wholePart = "0"
		centsPart = centsStr
		if len(centsPart) == 1 {
			centsPart = "0" + centsPart
		}
	}

	// Add thousands separators
	wholePart = addThousandsSeparator(wholePart, locale)

	var result string
	
	if locale == "nl-NL" {
		// Format: € 1.234,56 or € 1.234,56-
		result = symbol + " " + wholePart + "," + centsPart
		if negative {
			result += "-"
		} else {
			result += " "
		}
	} else {
		// Format: $1,234.56 or ($1,234.56)
		if negative {
			result = "(" + symbol + wholePart + "." + centsPart + ")"
		} else {
			result = symbol + wholePart + "." + centsPart + " "
		}
	}

	return result, nil
}

func addThousandsSeparator(s string, locale string) string {
	if len(s) <= 3 {
		return s
	}
	
	var sb strings.Builder
	count := 0
	for i := len(s) - 1; i >= 0; i-- {
		sb.WriteString(string(s[i]))
		count++
		if count%3 == 0 && i > 0 {
			if locale == "nl-NL" {
				sb.WriteString(".")
			} else {
				sb.WriteString(",")
			}
		}
	}
	
	// Reverse the string
	str := sb.String()
	runes := []rune(str)
	for i, j := 0, len(runes)-1; i < j; i, j = i+1, j-1 {
		runes[i], runes[j] = runes[j], runes[i]
	}
	return string(runes)
}
