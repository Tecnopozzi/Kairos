import java.util.ArrayList;
import java.util.List;

public class Transpose {
    public String transpose(String toTranspose) {
        if (toTranspose.isEmpty()) {
            return "";
        }

        List<String> lines = new ArrayList<>();
        for (String line : toTranspose.split("\n")) {
            lines.add(line);
        }

        int maxLen = 0;
        for (String line : lines) {
            if (line.length() > maxLen) {
                maxLen = line.length();
            }
        }

        StringBuilder result = new StringBuilder();
        for (int i = 0; i < maxLen; i++) {
            StringBuilder row = new StringBuilder();
            for (int j = 0; j < lines.size(); j++) {
                String line = lines.get(j);
                if (i < line.length()) {
                    row.append(line.charAt(i));
                } else {
                    // Check if we need to pad with space
                    // We only pad if there is a character further down in this column
                    boolean hasCharBelow = false;
                    for (int k = j + 1; k < lines.size(); k++) {
                        if (i < lines.get(k).length()) {
                            hasCharBelow = true;
                            break;
                        }
                    }
                    if (hasCharBelow) {
                        row.append(' ');
                    }
                }
            }
            if (i > 0) {
                result.append('\n');
            }
            result.append(row);
        }

        return result.toString();
    }
}
