import java.util.List;

class OpticalCharacterReader {

    String parse(List<String> input) {
        if (input.size() % 4 != 0) {
            throw new IllegalArgumentException("Number of input rows must be a positive multiple of 4");
        }

        StringBuilder result = new StringBuilder();
        int numRows = input.size();
        
        for (int row = 0; row < numRows; row += 4) {
            List<String> block = input.subList(row, row + 4);
            
            // Check if all lines in the block have the same length
            int len = block.get(0).length();
            for (String line : block) {
                if (line.length() != len) {
                    throw new IllegalArgumentException("Invalid input size");
                }
            }
            
            if (len % 3 != 0) {
                throw new IllegalArgumentException("Number of input columns must be a positive multiple of 3");
            }
            
            int numDigits = len / 3;
            for (int i = 0; i < numDigits; i++) {
                String digit = 
                    block.get(0).substring(i * 3, i * 3 + 3) +
                    block.get(1).substring(i * 3, i * 3 + 3) +
                    block.get(2).substring(i * 3, i * 3 + 3);
                
                result.append(convertDigit(digit));
            }
            
            if (row + 4 < numRows) {
                result.append(",");
            }
        }
        
        return result.toString();
    }
    
    private String convertDigit(String digit) {
        switch (digit) {
            case " _ | ||_|": return "0";
            case "     |  |": return "1";
            case " _  _||_ ": return "2";
            case " _  _| _|": return "3";
            case "   |_|  |": return "4";
            case " _ |_  _|": return "5";
            case " _ |_ |_|": return "6";
            case " _   |  |": return "7";
            case " _ |_||_|": return "8";
            case " _ |_| _|": return "9";
            default: return "?";
        }
    }
}
