import java.util.List;
import java.util.ArrayList;
import java.util.Collections;

class VariableLengthQuantity {

    List<String> encode(List<Long> numbers) {
        List<String> encoded = new ArrayList<>();
        for (Long number : numbers) {
            encoded.addAll(encodeSingle(number));
        }
        return encoded;
    }

    List<String> decode(List<Long> bytes) {
        List<String> decoded = new ArrayList<>();
        long accumulator = 0;
        boolean incompleteSequence = false;

        for (Long b : bytes) {
            if (b < 0 || b > 255) {
                throw new IllegalArgumentException("Invalid byte value");
            }
            
            int byteVal = b.intValue();
            boolean isLast = (byteVal & 0x80) == 0;
            int dataBits = byteVal & 0x7F;

            accumulator = (accumulator << 7) | dataBits;

            if (isLast) {
                decoded.add(String.format("0x%x", accumulator));
                accumulator = 0;
                incompleteSequence = false;
            } else {
                incompleteSequence = true;
            }
        }

        if (incompleteSequence) {
            throw new IllegalArgumentException("Invalid variable-length quantity encoding");
        }

        return decoded;
    }

    private List<String> encodeSingle(Long number) {
        if (number < 0) {
            throw new IllegalArgumentException("Negative values are not supported");
        }
        
        List<String> parts = new ArrayList<>();
        if (number == 0) {
            parts.add("0x00");
            return parts;
        }

        // We need to extract 7-bit chunks from the number.
        // Since we need to output MSB first, we can collect them in reverse order or use recursion/stack.
        // Or simply shift right and mask.
        
        long n = number;
        List<Integer> chunks = new ArrayList<>();
        while (n > 0) {
            chunks.add((int)(n & 0x7F));
            n >>>= 7;
        }
        
        // chunks are in LSB to MSB order. We need to output MSB to LSB.
        // The MSB chunk is the last one added to chunks.
        // For the MSB chunk, the continuation bit (bit 7) should be 0.
        // For all other chunks, the continuation bit should be 1.
        
        Collections.reverse(chunks);
        
        for (int i = 0; i < chunks.size(); i++) {
            int chunk = chunks.get(i);
            if (i < chunks.size() - 1) {
                chunk |= 0x80; // Set continuation bit
            }
            parts.add(String.format("0x%02X", chunk));
        }
        
        return parts;
    }
}
