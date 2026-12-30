import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;

public class Ledger {
    public LedgerEntry createLedgerEntry(String d, String desc, int c) {
        LedgerEntry le = new LedgerEntry();
        le.setChange(c);
        le.setDescription(desc);
        le.setLocalDate(LocalDate.parse(d, DateTimeFormatter.ofPattern("yyyy-MM-dd")));
        return le;
    }

    public String format(String cur, String loc, LedgerEntry[] entries) {
        if (!cur.equals("USD") && !cur.equals("EUR")) {
            throw new IllegalArgumentException("Invalid currency");
        }
        if (!loc.equals("en-US") && !loc.equals("nl-NL")) {
            throw new IllegalArgumentException("Invalid locale");
        }

        LedgerConfig config = new LedgerConfig(cur, loc);
        StringBuilder sb = new StringBuilder();
        sb.append(config.header);

        List<LedgerEntry> ledgerEntries = new ArrayList<>();
        for (LedgerEntry entry : entries) {
            ledgerEntries.add(entry);
        }

        Collections.sort(ledgerEntries, Comparator.comparing(LedgerEntry::getLocalDate));

        for (LedgerEntry entry : ledgerEntries) {
            String date = entry.getLocalDate().format(DateTimeFormatter.ofPattern(config.datePattern));
            String desc = entry.getDescription();
            if (desc.length() > 25) {
                desc = desc.substring(0, 22) + "...";
            }

            String formattedAmount = formatAmount(cur, loc, entry.getChange());

            sb.append("\n");
            sb.append(String.format("%s | %-25s | %13s", date, desc, formattedAmount));
        }

        return sb.toString();
    }

    private String formatAmount(String currency, String locale, double change) {
        String symbol = currency.equals("USD") ? "$" : "€";
        String decSep = locale.equals("en-US") ? "." : ",";
        String thSep = locale.equals("en-US") ? "," : ".";
        
        String amountStr = String.format("%d", Math.abs((int) change));
        
        // Add thousands separator
        StringBuilder sb = new StringBuilder();
        int count = 0;
        for (int i = amountStr.length() - 1; i >= 0; i--) {
            if (count > 0 && count % 3 == 0) {
                sb.insert(0, thSep);
            }
            sb.insert(0, amountStr.charAt(i));
            count++;
        }
        String formattedValue = sb.toString();
        
        // Handle decimal part
        String decimalPart = String.format("%02d", Math.abs(change) % 100);
        
        String fullAmount = symbol + (locale.equals("nl-NL") ? " " : "") + formattedValue + decSep + decimalPart;
        
        if (change < 0) {
            if (locale.equals("en-US")) {
                return "(" + fullAmount + ")";
            } else {
                return symbol + " -" + formattedValue + decSep + decimalPart + " ";
            }
        } else {
            if (locale.equals("nl-NL")) {
                return " " + fullAmount + " ";
            } else {
                return fullAmount + " ";
            }
        }
    }

    public static class LedgerEntry {
        LocalDate localDate;
        String description;
        double change;

        public LocalDate getLocalDate() {
            return localDate;
        }

        public void setLocalDate(LocalDate localDate) {
            this.localDate = localDate;
        }

        public String getDescription() {
            return description;
        }

        public void setDescription(String description) {
            this.description = description;
        }

        public double getChange() {
            return change;
        }

        public void setChange(double change) {
            this.change = change;
        }
    }

    private static class LedgerConfig {
        String header;
        String datePattern;
        String currencySymbol;

        public LedgerConfig(String currency, String locale) {
            if (currency.equals("USD")) {
                this.currencySymbol = "$";
            } else {
                this.currencySymbol = "€";
            }

            if (locale.equals("en-US")) {
                this.datePattern = "MM/dd/yyyy";
                this.header = "Date       | Description               | Change       ";
            } else {
                this.datePattern = "dd/MM/yyyy";
                this.header = "Datum      | Omschrijving              | Verandering  ";
            }
        }
    }
}
