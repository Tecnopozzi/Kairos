import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

public class SgfParsing {
    public SgfNode parse(String input) throws SgfParsingException {
        if (input == null || input.isEmpty()) {
            throw new SgfParsingException("invalid input");
        }

        int[] index = new int[] {0};
        SgfNode root = parseNode(input, index);

        if (index[0] != input.length()) {
            throw new SgfParsingException("expected end of input");
        }

        return root;
    }

    private SgfNode parseNode(String input, int[] index) throws SgfParsingException {
        if (index[0] >= input.length() || input.charAt(index[0]) != '(') {
            throw new SgfParsingException("expected '('");
        }
        index[0]++; // consume '('

        if (index[0] >= input.length() || input.charAt(index[0]) != ';') {
            throw new SgfParsingException("expected ';'");
        }
        index[0]++; // consume ';'

        Map<String, List<String>> properties = new LinkedHashMap<>();

        // Parse properties
        while (index[0] < input.length() && input.charAt(index[0]) != ';' && input.charAt(index[0]) != ')') {
            String key = parseKey(input, index);
            List<String> values = new ArrayList<>();

            while (index[0] < input.length() && input.charAt(index[0]) == '[') {
                values.add(parseValue(input, index));
            }

            if (values.isEmpty()) {
                throw new SgfParsingException("expected value after key");
            }

            // Check for duplicate keys
            if (properties.containsKey(key)) {
                throw new SgfParsingException("duplicate key");
            }

            properties.put(key, values);
        }

        SgfNode currentNode = new SgfNode(properties);

        // Parse children
        while (index[0] < input.length() && input.charAt(index[0]) == '(') {
            currentNode.add(parseNode(input, index));
        }

        if (index[0] >= input.length() || input.charAt(index[0]) != ')') {
            throw new SgfParsingException("expected ')'");
        }
        index[0]++; // consume ')'

        return currentNode;
    }

    private String parseKey(String input, int[] index) throws SgfParsingException {
        StringBuilder sb = new StringBuilder();
        while (index[0] < input.length() && Character.isUpperCase(input.charAt(index[0]))) {
            sb.append(input.charAt(index[0]));
            index[0]++;
        }

        if (sb.length() == 0) {
            throw new SgfParsingException("invalid key");
        }

        return sb.toString();
    }

    private String parseValue(String input, int[] index) throws SgfParsingException {
        if (index[0] >= input.length() || input.charAt(index[0]) != '[') {
            throw new SgfParsingException("expected '['");
        }
        index[0]++; // consume '['

        StringBuilder sb = new StringBuilder();
        while (index[0] < input.length() && input.charAt(index[0]) != ']') {
            char c = input.charAt(index[0]);
            if (c == '\\') {
                index[0]++; // consume '\'
                if (index[0] >= input.length()) {
                    throw new SgfParsingException("unexpected end of input");
                }
                char next = input.charAt(index[0]);
                if (next == '\n') {
                    sb.append('\n');
                } else if (Character.isWhitespace(next)) {
                    sb.append(' ');
                } else {
                    sb.append(next);
                }
            } else if (c == '\n') {
                sb.append('\n');
            } else {
                sb.append(c);
            }
            index[0]++;
        }

        if (index[0] >= input.length() || input.charAt(index[0]) != ']') {
            throw new SgfParsingException("expected ']'");
        }
        index[0]++; // consume ']'

        return sb.toString();
    }
}
