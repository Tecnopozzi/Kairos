class PigLatinTranslator {
    public String translate(String word) {
        String[] words = word.split(" ");
        StringBuilder result = new StringBuilder();
        
        for (int i = 0; i < words.length; i++) {
            result.append(translateWord(words[i]));
            if (i < words.length - 1) {
                result.append(" ");
            }
        }
        
        return result.toString();
    }

    private String translateWord(String word) {
        if (word.isEmpty()) {
            return word;
        }

        // Rule 1: If a word begins with a vowel sound, add "ay" to the end.
        // Vowels are a, e, i, o, u. Also "xr" and "yt" at start.
        if (word.startsWith("xr") || word.startsWith("yt")) {
            return word + "ay";
        }
        
        if (isVowel(word.charAt(0))) {
            return word + "ay";
        }

        // Find the split point for consonant clusters
        int splitIndex = 0;
        while (splitIndex < word.length()) {
            char c = word.charAt(splitIndex);
            if (isVowel(c)) {
                // Special case for 'qu'
                if (c == 'u' && splitIndex > 0 && word.charAt(splitIndex - 1) == 'q') {
                    splitIndex++;
                    break;
                }
                break;
            }
            // Special case for 'y' acting as a vowel
            // 'y' is a vowel if it's not the first letter
            if (c == 'y' && splitIndex > 0) {
                break;
            }
            splitIndex++;
        }

        String prefix = word.substring(0, splitIndex);
        String suffix = word.substring(splitIndex);
        
        return suffix + prefix + "ay";
    }

    private boolean isVowel(char c) {
        return c == 'a' || c == 'e' || c == 'i' || c == 'o' || c == 'u';
    }
}
