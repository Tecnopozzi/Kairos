import java.util.stream.IntStream;

class BottleSong {

    String recite(int startBottles, int takeDown) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < takeDown; i++) {
            if (i > 0) {
                sb.append("\n\n");
            }
            sb.append(verse(startBottles - i));
        }
        return sb.toString();
    }

    private String verse(int bottles) {
        String currentBottleText = bottles == 1 ? "One" : capitalize(numberToWord(bottles));
        int nextBottleCount = bottles - 1;
        String nextBottleText = nextBottleCount == 0 ? "no" : numberToWord(nextBottleCount);
        String nextBottleCapitalized = capitalize(nextBottleText);
        
        String currentBottlePlural = bottles == 1 ? "bottle" : "bottles";
        String nextBottlePlural = nextBottleCount == 1 ? "bottle" : "bottles";

        return String.format("%s green %s hanging on the wall,\n" +
                             "%s green %s hanging on the wall,\n" +
                             "And if one green bottle should accidentally fall,\n" +
                             "There'll be %s green %s hanging on the wall.",
                             currentBottleText, currentBottlePlural,
                             currentBottleText, currentBottlePlural,
                             nextBottleCapitalized, nextBottlePlural);
    }

    private String numberToWord(int number) {
        switch (number) {
            case 0: return "no";
            case 1: return "one";
            case 2: return "two";
            case 3: return "three";
            case 4: return "four";
            case 5: return "five";
            case 6: return "six";
            case 7: return "seven";
            case 8: return "eight";
            case 9: return "nine";
            case 10: return "ten";
            default: return "";
        }
    }

    private String capitalize(String str) {
        if (str == null || str.isEmpty()) {
            return str;
        }
        return str.substring(0, 1).toUpperCase() + str.substring(1);
    }
}
