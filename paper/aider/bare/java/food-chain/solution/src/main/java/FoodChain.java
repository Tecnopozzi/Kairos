class FoodChain {

    private static final String[] ANIMALS = {
        "fly",
        "spider",
        "bird",
        "cat",
        "dog",
        "goat",
        "cow",
        "horse"
    };

    private static final String[] REACTIONS = {
        "",
        "It wriggled and jiggled and tickled inside her.",
        "How absurd to swallow a bird!",
        "Imagine that, to swallow a cat!",
        "What a hog, to swallow a dog!",
        "Just opened her throat and swallowed a goat!",
        "I don't know how she swallowed a cow!",
        "She's dead, of course!"
    };

    String verse(int verse) {
        int index = verse - 1;
        StringBuilder sb = new StringBuilder();
        sb.append("I know an old lady who swallowed a ").append(ANIMALS[index]).append(".");

        if (verse == 8) {
            sb.append("\n").append(REACTIONS[index]);
            return sb.toString();
        }

        if (index > 0) {
            sb.append("\n").append(REACTIONS[index]);
        }

        for (int i = index; i > 0; i--) {
            sb.append("\n").append("She swallowed the ").append(ANIMALS[i]).append(" to catch the ").append(ANIMALS[i - 1]);
            if (i - 1 == 1) {
                sb.append(" that wriggled and jiggled and tickled inside her");
            }
            sb.append(".");
        }

        sb.append("\n").append("I don't know why she swallowed the fly. Perhaps she'll die.");
        return sb.toString();
    }

    String verses(int startVerse, int endVerse) {
        StringBuilder sb = new StringBuilder();
        for (int i = startVerse; i <= endVerse; i++) {
            sb.append(verse(i)).append("\n\n");
        }
        return sb.toString();
    }

}
