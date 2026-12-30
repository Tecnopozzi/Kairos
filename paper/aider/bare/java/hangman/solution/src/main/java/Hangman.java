import io.reactivex.Observable;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

enum Status {
    WON,
    LOST,
    ONGOING
}

enum Part {
    HANGMAN_HEAD,
    HANGMAN_BODY,
    HANGMAN_LEFT_ARM,
    HANGMAN_RIGHT_ARM,
    HANGMAN_LEFT_LEG,
    HANGMAN_RIGHT_LEG
}

class Hangman {

    Observable<Output> play(Observable<String> words, Observable<String> letters) {
        
        // Create a stream of events. 
        // Words trigger a new game. Letters trigger a guess.
        
        Observable<String> wordEvents = words.map(w -> "WORD:" + w);
        Observable<String> letterEvents = letters.map(l -> "LETTER:" + l);
        
        Observable<String> events = Observable.merge(wordEvents, letterEvents);
        
        return events.scan(
            new State(null, "", new HashSet<>(), new HashSet<>()),
            (state, event) -> {
                if (event.startsWith("WORD:")) {
                    String newWord = event.substring(5);
                    return new State(newWord, newWord, new HashSet<>(), new HashSet<>());
                } else if (event.startsWith("LETTER:")) {
                    String letter = event.substring(7);
                    if (state.currentWord == null) {
                        return state;
                    }
                    
                    Set<String> newGuesses = new HashSet<>(state.guesses);
                    Set<String> newMisses = new HashSet<>(state.misses);
                    
                    newGuesses.add(letter);
                    
                    if (!state.currentWord.contains(letter)) {
                        newMisses.add(letter);
                    }
                    
                    StringBuilder sb = new StringBuilder();
                    for (char c : state.currentWord.toCharArray()) {
                        if (newGuesses.contains(Character.toString(c))) {
                            sb.append(c);
                        } else {
                            sb.append('_');
                        }
                    }
                    String discovered = sb.toString();
                    
                    return new State(state.currentWord, discovered, newGuesses, newMisses);
                }
                return state;
            }
        ).map(state -> {
            if (state.currentWord == null) {
                return Output.empty();
            }
            
            List<Part> parts = Arrays.asList(
                Part.HANGMAN_HEAD,
                Part.HANGMAN_BODY,
                Part.HANGMAN_LEFT_ARM,
                Part.HANGMAN_RIGHT_ARM,
                Part.HANGMAN_LEFT_LEG,
                Part.HANGMAN_RIGHT_LEG
            );
            
            int missCount = state.misses.size();
            if (missCount > 6) missCount = 6;
            
            List<Part> visibleParts = parts.subList(0, missCount);
            
            Status status = Status.ONGOING;
            if (state.discovered.equals(state.currentWord)) {
                status = Status.WON;
            } else if (missCount >= 6) {
                status = Status.LOST;
            }
            
            return new Output(
                state.currentWord,
                state.discovered,
                state.guesses,
                state.misses,
                visibleParts,
                status
            );
        });
    }
    
    private static class State {
        String currentWord;
        String discovered;
        Set<String> guesses;
        Set<String> misses;
        
        State(String currentWord, String discovered, Set<String> guesses, Set<String> misses) {
            this.currentWord = currentWord;
            this.discovered = discovered;
            this.guesses = guesses;
            this.misses = misses;
        }
    }
}
