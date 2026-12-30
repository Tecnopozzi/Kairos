import java.math.BigInteger;
import java.util.ArrayList;
import java.util.List;

class BaseConverter {
    private final BigInteger value;

    BaseConverter(int originalBase, int[] originalDigits) {
        if (originalBase < 2) {
            throw new IllegalArgumentException("Base must be >= 2");
        }
        for (int digit : originalDigits) {
            if (digit < 0 || digit >= originalBase) {
                throw new IllegalArgumentException("All digits must be >= 0 and < base");
            }
        }
        
        this.value = BigInteger.ZERO;
        BigInteger base = BigInteger.valueOf(originalBase);
        for (int digit : originalDigits) {
            this.value = this.value.multiply(base).add(BigInteger.valueOf(digit));
        }
    }

    int[] convertToBase(int newBase) {
        if (newBase < 2) {
            throw new IllegalArgumentException("Base must be >= 2");
        }
        
        if (value.equals(BigInteger.ZERO)) {
            return new int[]{0};
        }
        
        BigInteger base = BigInteger.valueOf(newBase);
        List<Integer> digitList = new ArrayList<>();
        BigInteger current = value;
        
        while (!current.equals(BigInteger.ZERO)) {
            BigInteger[] divRem = current.divideAndRemainder(base);
            digitList.add(divRem[1].intValue());
            current = divRem[0];
        }
        
        // The digits are collected in reverse order (least significant first)
        int[] result = new int[digitList.size()];
        for (int i = 0; i < result.length; i++) {
            result[i] = digitList.get(result.length - 1 - i);
        }
        
        return result;
    }
}
