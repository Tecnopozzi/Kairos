#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    NotEnoughPinsLeft,
    GameComplete,
}

pub struct BowlingGame {
    rolls: Vec<u16>,
}

impl BowlingGame {
    pub fn new() -> Self {
        BowlingGame {
            rolls: Vec::new(),
        }
    }

    pub fn roll(&mut self, pins: u16) -> Result<(), Error> {
        if Self::is_game_complete(&self.rolls) {
            return Err(Error::GameComplete);
        }

        if pins > 10 {
            return Err(Error::NotEnoughPinsLeft);
        }

        // Validate pins in current frame context
        let mut pins_thrown_in_current_frame = 0;
        let mut frame_count = 0;
        let mut roll_index = 0;

        // Simulate the game state up to the current roll to validate
        // We need to check if adding this roll violates any rules
        // This is tricky because we don't know the future rolls.
        // However, we can check constraints based on current history.
        
        // Let's iterate through existing rolls to find the current frame being played
        while roll_index < self.rolls.len() {
            if frame_count < 10 {
                // Standard frames 1-9
                if self.rolls[roll_index] == 10 {
                    // Strike
                    roll_index += 1;
                    frame_count += 1;
                } else {
                    // First ball of a frame
                    pins_thrown_in_current_frame = self.rolls[roll_index];
                    roll_index += 1;
                    
                    // If this is the last roll in the vector, we are about to add the second ball
                    if roll_index == self.rolls.len() {
                        if pins_thrown_in_current_frame + pins > 10 {
                            return Err(Error::NotEnoughPinsLeft);
                        }
                        return Ok(());
                    }
                    
                    // Second ball of a frame
                    let second_ball = self.rolls[roll_index];
                    if pins_thrown_in_current_frame + second_ball > 10 {
                        return Err(Error::NotEnoughPinsLeft);
                    }
                    roll_index += 1;
                    frame_count += 1;
                }
            } else {
                // 10th frame logic
                // By the time we are here, we have processed 9 frames.
                // The remaining rolls in self.rolls belong to the 10th frame.
                break;
            }
        }

        // If we broke out or finished the loop, roll_index points to where the new roll will be appended
        // Or if self.rolls was empty, roll_index is 0.
        
        // Let's restart validation specifically for the 10th frame if we are there,
        // or general validation if we are in frames 1-9.
        
        // Actually, the above loop only validates *existing* rolls. It doesn't validate the *new* roll
        // against the state *before* it was added, except for the specific case where it's the second ball
        // of a frame in frames 1-9.
        
        // Let's do a simpler validation:
        // 1. Check if game is already complete (handled at start)
        // 2. Check if pins > 10 (handled)
        // 3. Check if pins + previous pins in current frame > 10
        
        // Re-evaluate current frame state
        let mut current_frame_pins = 0;
        let mut is_first_ball_in_frame = true;
        let mut frames_completed = 0;
        
        for &roll in &self.rolls {
            if frames_completed >= 10 {
                break;
            }
            
            if is_first_ball_in_frame {
                if roll == 10 {
                    // Strike
                    frames_completed += 1;
                    is_first_ball_in_frame = true;
                } else {
                    current_frame_pins = roll;
                    is_first_ball_in_frame = false;
                }
            } else {
                // Second ball
                if current_frame_pins + roll > 10 {
                    return Err(Error::NotEnoughPinsLeft);
                }
                frames_completed += 1;
                is_first_ball_in_frame = true;
                current_frame_pins = 0;
            }
        }
        
        // Now handle the new roll
        if frames_completed >= 10 {
             // This shouldn't happen because we checked is_game_complete at the start
             return Err(Error::GameComplete);
        }
        
        if is_first_ball_in_frame {
            // First ball of a frame
            if frames_completed < 9 {
                // Frames 1-9
                if pins > 10 {
                    return Err(Error::NotEnoughPinsLeft);
                }
            } else {
                // 10th frame, first ball
                // No specific limit other than 10, but we need to check subsequent rolls later?
                // No, just 10 is max for a single roll.
                if pins > 10 {
                    return Err(Error::NotEnoughPinsLeft);
                }
            }
        } else {
            // Second ball of a frame (frames 1-9)
            if current_frame_pins + pins > 10 {
                return Err(Error::NotEnoughPinsLeft);
            }
        }

        self.rolls.push(pins);
        Ok(())
    }

    pub fn score(&self) -> Option<u16> {
        if !Self::is_game_complete(&self.rolls) {
            return None;
        }

        let mut score = 0;
        let mut roll_index = 0;
        
        for _frame in 0..10 {
            if roll_index >= self.rolls.len() {
                return None; // Should not happen if game is complete
            }
            
            if self.rolls[roll_index] == 10 {
                // Strike
                score += 10;
                // Next two rolls
                if roll_index + 1 >= self.rolls.len() || roll_index + 2 >= self.rolls.len() {
                    return None;
                }
                score += self.rolls[roll_index + 1];
                score += self.rolls[roll_index + 2];
                roll_index += 1;
            } else if roll_index + 1 < self.rolls.len() {
                // Open frame or Spare
                let first = self.rolls[roll_index];
                let second = self.rolls[roll_index + 1];
                
                if first + second == 10 {
                    // Spare
                    score += 10;
                    if roll_index + 2 >= self.rolls.len() {
                        return None;
                    }
                    score += self.rolls[roll_index + 2];
                    roll_index += 2;
                } else {
                    // Open frame
                    score += first + second;
                    roll_index += 2;
                }
            } else {
                // Should not happen for a complete game
                return None;
            }
        }
        
        Some(score)
    }
}

impl BowlingGame {
    fn is_game_complete(rolls: &[u16]) -> bool {
        if rolls.is_empty() {
            return false;
        }
        
        let mut roll_index = 0;
        let mut frames_completed = 0;
        
        while roll_index < rolls.len() && frames_completed < 10 {
            if rolls[roll_index] == 10 {
                // Strike
                frames_completed += 1;
                roll_index += 1;
            } else {
                if roll_index + 1 >= rolls.len() {
                    return false;
                }
                let first = rolls[roll_index];
                let second = rolls[roll_index + 1];
                
                if first + second > 10 {
                    return false; // Invalid state
                }
                
                frames_completed += 1;
                roll_index += 2;
            }
        }
        
        if frames_completed < 10 {
            return false;
        }
        
        // 10th frame special logic
        // If we are here, we have completed 10 frames of throws.
        // But for the 10th frame, if it was a strike or spare, there are fill balls.
        
        // Let's re-simulate the 10th frame specifically to ensure it's complete
        // We need to find where the 10th frame starts.
        
        let mut idx = 0;
        let mut frame = 0;
        
        while frame < 9 {
            if idx >= rolls.len() { return false; }
            if rolls[idx] == 10 {
                idx += 1;
            } else {
                if idx + 1 >= rolls.len() { return false; }
                idx += 2;
            }
            frame += 1;
        }
        
        // Now idx is at the start of the 10th frame
        if idx >= rolls.len() { return false; }
        
        let first = rolls[idx];
        
        if first == 10 {
            // Strike in 10th frame
            // Needs 2 more rolls
            if idx + 2 >= rolls.len() { return false; }
            // Check if fill balls are valid (sum <= 10 unless first was strike? No, fill balls don't have sum constraint like normal frames)
            // Actually, fill balls just need to be valid rolls (<= 10).
            // And if the first fill ball is a strike, the second is allowed.
            // The only constraint is that you can't have more than 3 rolls in the 10th frame total.
            // Since we checked idx + 2, we have 3 rolls total (Strike + 2).
            // Is it possible to have more? No, because is_game_complete checks if game is complete.
            // If there were more rolls, the game wouldn't be complete yet?
            // Wait, if someone rolls 4 times in the 10th frame, is that possible?
            // Strike, Strike, Strike -> 3 rolls.
            // Strike, Spare -> 3 rolls.
            // Open -> 2 rolls.
            // So max rolls in 10th frame is 3.
            return true;
        } else {
            // Not a strike
            if idx + 1 >= rolls.len() { return false; }
            let second = rolls[idx + 1];
            
            if first + second > 10 {
                return false;
            }
            
            if first + second == 10 {
                // Spare
                // Needs 1 more roll
                if idx + 2 >= rolls.len() { return false; }
                return true;
            } else {
                // Open frame
                return true;
            }
        }
    }
}
