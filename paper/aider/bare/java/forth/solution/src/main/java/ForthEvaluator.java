import java.util.List;
import java.util.ArrayDeque;
import java.util.Deque;
import java.util.HashMap;
import java.util.Map;
import java.util.ArrayList;
import java.util.Arrays;

class ForthEvaluator {
    List<Integer> evaluateProgram(List<String> input) {
        Deque<Integer> stack = new ArrayDeque<>();
        Map<String, List<String>> userWords = new HashMap<>();
        
        for (String line : input) {
            String trimmed = line.trim();
            if (trimmed.startsWith(":")) {
                parseDefinition(trimmed, userWords);
            } else {
                evaluate(trimmed, stack, userWords);
            }
        }
        
        return new ArrayList<>(stack.descendingIterator());
    }

    private void parseDefinition(String line, Map<String, List<String>> userWords) {
        // Format: : word-name definition ;
        // Remove leading colon
        String withoutColon = line.substring(1).trim();
        // Remove trailing semicolon
        String withoutSemicolon = withoutColon.substring(0, withoutColon.length() - 1).trim();
        
        String[] parts = withoutSemicolon.split("\\s+");
        String wordName = parts[0].toLowerCase();
        
        // Check if word name is a number (invalid definition)
        try {
            Integer.parseInt(wordName);
            throw new IllegalArgumentException("Cannot redefine numbers");
        } catch (NumberFormatException e) {
            // It's a valid word name
        }

        List<String> definition = new ArrayList<>();
        for (int i = 1; i < parts.length; i++) {
            definition.add(parts[i].toLowerCase());
        }
        
        userWords.put(wordName, definition);
    }

    private void evaluate(String line, Deque<Integer> stack, Map<String, List<String>> userWords) {
        String[] tokens = line.split("\\s+");
        for (String token : tokens) {
            String lowerToken = token.toLowerCase();
            if (userWords.containsKey(lowerToken)) {
                List<String> definition = userWords.get(lowerToken);
                for (String defToken : definition) {
                    processToken(defToken, stack, userWords);
                }
            } else {
                processToken(lowerToken, stack, userWords);
            }
        }
    }

    private void processToken(String token, Deque<Integer> stack, Map<String, List<String>> userWords) {
        switch (token) {
            case "+":
                if (stack.size() < 2) throw new IllegalArgumentException("Addition requires that the stack contain at least 2 values");
                int b = stack.pop();
                int a = stack.pop();
                stack.push(a + b);
                break;
            case "-":
                if (stack.size() < 2) throw new IllegalArgumentException("Subtraction requires that the stack contain at least 2 values");
                b = stack.pop();
                a = stack.pop();
                stack.push(a - b);
                break;
            case "*":
                if (stack.size() < 2) throw new IllegalArgumentException("Multiplication requires that the stack contain at least 2 values");
                b = stack.pop();
                a = stack.pop();
                stack.push(a * b);
                break;
            case "/":
                if (stack.size() < 2) throw new IllegalArgumentException("Division requires that the stack contain at least 2 values");
                b = stack.pop();
                a = stack.pop();
                if (b == 0) throw new IllegalArgumentException("Division by 0 is not allowed");
                stack.push(a / b);
                break;
            case "dup":
                if (stack.isEmpty()) throw new IllegalArgumentException("Duplicating requires that the stack contain at least 1 value");
                int dupVal = stack.peek();
                stack.push(dupVal);
                break;
            case "drop":
                if (stack.isEmpty()) throw new IllegalArgumentException("Dropping requires that the stack contain at least 1 value");
                stack.pop();
                break;
            case "swap":
                if (stack.size() < 2) throw new IllegalArgumentException("Swapping requires that the stack contain at least 2 values");
                int sB = stack.pop();
                int sA = stack.pop();
                stack.push(sB);
                stack.push(sA);
                break;
            case "over":
                if (stack.size() < 2) throw new IllegalArgumentException("Overing requires that the stack contain at least 2 values");
                int oB = stack.pop();
                int oA = stack.pop();
                stack.push(oA);
                stack.push(oB);
                stack.push(oA);
                break;
            default:
                try {
                    stack.push(Integer.parseInt(token));
                } catch (NumberFormatException e) {
                    throw new IllegalArgumentException("No definition available for operator \"" + token + "\"");
                }
                break;
        }
    }
}
