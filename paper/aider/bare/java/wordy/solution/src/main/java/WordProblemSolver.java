import java.util.regex.Pattern;
import java.util.regex.Matcher;

class WordProblemSolver {
    int solve(final String wordProblem) {
        if (!wordProblem.startsWith("What is ") || !wordProblem.endsWith("?")) {
            throw new IllegalArgumentException();
        }

        String expression = wordProblem.substring(8, wordProblem.length() - 1);
        
        if (expression.isEmpty()) {
            throw new IllegalArgumentException();
        }

        // Pattern to match the first number (possibly negative)
        Matcher firstNumMatcher = Pattern.compile("^(-?\\d+)").matcher(expression);
        if (!firstNumMatcher.find()) {
            throw new IllegalArgumentException();
        }
        
        int result = Integer.parseInt(firstNumMatcher.group(1));
        String remaining = expression.substring(firstNumMatcher.end());
        
        while (!remaining.trim().isEmpty()) {
            remaining = remaining.trim();
            
            String operator = "";
            if (remaining.startsWith("plus ")) {
                operator = "+";
                remaining = remaining.substring(5);
            } else if (remaining.startsWith("minus ")) {
                operator = "-";
                remaining = remaining.substring(6);
            } else if (remaining.startsWith("multiplied by ")) {
                operator = "*";
                remaining = remaining.substring(16);
            } else if (remaining.startsWith("divided by ")) {
                operator = "/";
                remaining = remaining.substring(11);
            } else {
                // Invalid syntax or unknown operation
                throw new IllegalArgumentException();
            }
            
            // Parse the next number
            Matcher numMatcher = Pattern.compile("^(-?\\d+)").matcher(remaining);
            if (!numMatcher.find()) {
                throw new IllegalArgumentException();
            }
            
            int number = Integer.parseInt(numMatcher.group(1));
            remaining = remaining.substring(numMatcher.end());
            
            switch (operator) {
                case "+":
                    result += number;
                    break;
                case "-":
                    result -= number;
                    break;
                case "*":
                    result *= number;
                    break;
                case "/":
                    result /= number;
                    break;
                default:
                    throw new IllegalArgumentException();
            }
        }
        
        return result;
    }
}
