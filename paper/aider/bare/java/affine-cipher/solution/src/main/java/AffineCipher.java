import java.util.stream.Collectors;
import java.util.stream.IntStream;

public class AffineCipher {
    
    public String encode(String text, int coefficient1, int coefficient2){
        if (!isCoprime(coefficient1, 26)) {
            throw new IllegalArgumentException("Error: key A and size of alphabet M must be coprime.");
        }

        StringBuilder cleaned = new StringBuilder();
        for (char c : text.toLowerCase().toCharArray()) {
            if (Character.isLetterOrDigit(c)) {
                cleaned.append(c);
            }
        }

        StringBuilder result = new StringBuilder();
        for (char c : cleaned.toString().toCharArray()) {
            if (Character.isDigit(c)) {
                result.append(c);
            } else {
                int i = c - 'a';
                int encrypted = (coefficient1 * i + coefficient2) % 26;
                // Ensure positive result
                if (encrypted < 0) {
                    encrypted += 26;
                }
                result.append((char) (encrypted + 'a'));
            }
        }

        // Group into chunks of 5
        String encoded = result.toString();
        StringBuilder grouped = new StringBuilder();
        for (int i = 0; i < encoded.length(); i++) {
            if (i > 0 && i % 5 == 0) {
                grouped.append(" ");
            }
            grouped.append(encoded.charAt(i));
        }
        
        return grouped.toString();
    }

    public String decode(String text, int coefficient1, int coefficient2){
        if (!isCoprime(coefficient1, 26)) {
            throw new IllegalArgumentException("Error: key A and size of alphabet M must be coprime.");
        }

        int mmi = modInverse(coefficient1, 26);
        
        StringBuilder cleaned = new StringBuilder();
        for (char c : text.toLowerCase().toCharArray()) {
            if (Character.isLetterOrDigit(c)) {
                cleaned.append(c);
            }
        }

        StringBuilder result = new StringBuilder();
        for (char c : cleaned.toString().toCharArray()) {
            if (Character.isDigit(c)) {
                result.append(c);
            } else {
                int y = c - 'a';
                int decrypted = (mmi * (y - coefficient2)) % 26;
                // Ensure positive result
                if (decrypted < 0) {
                    decrypted += 26;
                }
                result.append((char) (decrypted + 'a'));
            }
        }
        
        return result.toString();
    }

    private boolean isCoprime(int a, int m) {
        return gcd(Math.abs(a), m) == 1;
    }

    private int gcd(int a, int b) {
        while (b != 0) {
            int temp = b;
            b = a % b;
            a = temp;
        }
        return a;
    }

    private int modInverse(int a, int m) {
        a = a % m;
        for (int x = 1; x < m; x++) {
            if ((a * x) % m == 1) {
                return x;
            }
        }
        throw new IllegalArgumentException("Modular inverse does not exist");
    }
}
