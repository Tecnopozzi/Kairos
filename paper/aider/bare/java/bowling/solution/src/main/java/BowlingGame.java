import java.util.ArrayList;
import java.util.List;

class BowlingGame {
    private final List<Integer> rolls = new ArrayList<>();
    private boolean finished = false;

    void roll(int pins) {
        if (finished) {
            throw new IllegalStateException("Cannot roll after game is finished");
        }
        if (pins < 0 || pins > 10) {
            throw new IllegalArgumentException("Invalid number of pins");
        }
        
        // Validate frame logic during roll to prevent invalid states
        if (!rolls.isEmpty()) {
            int frameStartIndex = 0;
            int currentRollIndex = 0;
            
            // Find the start of the current frame
            while (currentRollIndex < rolls.size()) {
                int firstRoll = rolls.get(currentRollIndex);
                
                if (firstRoll == 10) {
                    // Strike frame, next roll is second in frame
                    currentRollIndex++;
                    if (currentRollIndex == rolls.size()) {
                        // We are adding the second roll of a strike frame
                        // This is always valid (0-10)
                        break;
                    }
                    int secondRoll = rolls.get(currentRollIndex);
                    currentRollIndex++;
                    
                    if (secondRoll == 10) {
                        // Spare in strike frame? No, strike is 10. 
                        // If second roll is 10, it's actually a new strike frame starting?
                        // Wait, standard bowling: Strike is 1 pin knocked down? No, 10.
                        // If first is 10, second roll is first roll of next frame? 
                        // No. In a strike frame, you only throw 1 ball. The next ball is the start of the NEXT frame.
                        // So if we just added a ball, and the previous was a strike, we are starting a new frame.
                        // But wait, my loop logic above:
                        // If firstRoll == 10, currentRollIndex increments. 
                        // If currentRollIndex == size, we are done processing previous rolls.
                        // The new roll is being added NOW.
                        // So if previous was strike, we are starting a new frame.
                        // This logic is tricky inside the roll method because the list is growing.
                        
                        // Let's restart logic:
                        // We are adding 'pins' to the end of the list.
                        // We need to determine which frame this new roll belongs to.
                        break; 
                    } else {
                        // Second roll of a strike frame (which is actually first roll of next frame? No.)
                        // If frame 1 is Strike. Frame 2 starts.
                        // If frame 2 is Strike. Frame 3 starts.
                        // If frame 2 is Open (e.g. 3, 4). Frame 3 starts.
                        
                        // Let's just validate the sequence up to the new roll.
                        // It's easier to validate after adding, or check constraints.
                    }
                } else {
                    // Open frame or Spare frame
                    if (currentRollIndex + 1 >= rolls.size()) {
                        // We are adding the second roll of an open/spare frame
                        int secondRoll = pins;
                        if (firstRoll + secondRoll > 10) {
                            throw new IllegalArgumentException("Invalid number of pins");
                        }
                        if (firstRoll + secondRoll == 10) {
                            // Spare. Next roll starts new frame.
                        }
                        break;
                    } else {
                        int secondRoll = rolls.get(currentRollIndex + 1);
                        if (firstRoll + secondRoll > 10) {
                            throw new IllegalArgumentException("Invalid number of pins");
                        }
                        currentRollIndex += 2;
                    }
                }
            }
        }
        
        rolls.add(pins);
        
        // Check if game is finished
        checkGameFinished();
    }

    private void checkGameFinished() {
        if (rolls.isEmpty()) return;

        int rollIndex = 0;
        int frame = 0;
        
        while (frame < 9) {
            if (rollIndex >= rolls.size()) return; // Not finished yet
            
            if (rolls.get(rollIndex) == 10) {
                // Strike
                rollIndex++;
            } else {
                if (rollIndex + 1 >= rolls.size()) return; // Not finished yet
                int first = rolls.get(rollIndex);
                int second = rolls.get(rollIndex + 1);
                rollIndex += 2;
                if (first + second == 10) {
                    // Spare
                }
            }
            frame++;
        }
        
        // 10th frame logic
        if (rollIndex >= rolls.size()) return; // Not finished yet
        
        int first = rolls.get(rollIndex);
        if (first == 10) {
            // Strike in 10th frame
            if (rollIndex + 1 >= rolls.size()) return;
            int second = rolls.get(rollIndex + 1);
            if (second == 10) {
                // Strike in 10th frame, need one more
                if (rollIndex + 2 >= rolls.size()) return;
                // Finished if we have 3 rolls in 10th frame starting with strike
                finished = true;
            } else {
                // Spare or open in 10th frame (after strike)
                // Need one more roll
                if (rollIndex + 2 >= rolls.size()) return;
                finished = true;
            }
        } else {
            // Open or Spare in 10th frame
            if (rollIndex + 1 >= rolls.size()) return;
            int second = rolls.get(rollIndex + 1);
            if (first + second == 10) {
                // Spare, need one more
                if (rollIndex + 2 >= rolls.size()) return;
                finished = true;
            } else {
                // Open frame, game over
                finished = true;
            }
        }
    }

    int score() {
        if (!finished) {
            throw new IllegalStateException("Score cannot be taken until the end of the game");
        }
        
        int score = 0;
        int rollIndex = 0;
        
        for (int frame = 0; frame < 10; frame++) {
            if (rollIndex >= rolls.size()) {
                throw new IllegalStateException("Score cannot be taken until the end of the game");
            }
            
            if (rolls.get(rollIndex) == 10) {
                // Strike
                score += 10;
                if (rollIndex + 2 >= rolls.size()) {
                    throw new IllegalStateException("Score cannot be taken until the end of the game");
                }
                score += rolls.get(rollIndex + 1);
                score += rolls.get(rollIndex + 2);
                rollIndex++;
            } else {
                if (rollIndex + 1 >= rolls.size()) {
                    throw new IllegalStateException("Score cannot be taken until the end of the game");
                }
                int first = rolls.get(rollIndex);
                int second = rolls.get(rollIndex + 1);
                score += first + second;
                
                if (first + second == 10) {
                    // Spare
                    if (rollIndex + 2 >= rolls.size()) {
                        throw new IllegalStateException("Score cannot be taken until the end of the game");
                    }
                    score += rolls.get(rollIndex + 2);
                }
                rollIndex += 2;
            }
        }
        
        return score;
    }
}
