import java.util.Arrays;
import java.util.List;

class ResistorColorTrio {
    private static final List<String> COLORS = Arrays.asList(
        "black", "brown", "red", "orange", "yellow",
        "green", "blue", "violet", "grey", "white"
    );

    String label(String[] colors) {
        int digit1 = COLORS.indexOf(colors[0]);
        int digit2 = COLORS.indexOf(colors[1]);
        int exponent = COLORS.indexOf(colors[2]);

        long value = (digit1 * 10 + digit2) * (long) Math.pow(10, exponent);

        if (value >= 1_000_000_000 && value % 1_000_000_000 == 0) {
            return (value / 1_000_000_000) + " gigaohms";
        } else if (value >= 1_000_000 && value % 1_000_000 == 0) {
            return (value / 1_000_000) + " megaohms";
        } else if (value >= 1_000 && value % 1_000 == 0) {
            return (value / 1_000) + " kiloohms";
        } else {
            return value + " ohms";
        }
    }
}
