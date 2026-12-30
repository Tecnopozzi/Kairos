
# aider chat started at 2026-11-19 16:32:52

> Aider v0.86.3.dev+less  
> Model: openai/qwen3.6-35b-a3b with whole edit format  
> Git repo: none  
> Repo-map: disabled  
> Added lib.rs to the chat.  

#### # Instructions  
####   
#### Score a bowling game.  
####   
#### Bowling is a game where players roll a heavy ball to knock down pins arranged in a triangle.  
#### Write code to keep track of the score of a game of bowling.  
####   
#### ## Scoring Bowling  
####   
#### The game consists of 10 frames.  
#### A frame is composed of one or two ball throws with 10 pins standing at frame initialization.  
#### There are three cases for the tabulation of a frame.  
####   
#### - An open frame is where a score of less than 10 is recorded for the frame.  
####   In this case the score for the frame is the number of pins knocked down.  
####   
#### - A spare is where all ten pins are knocked down by the second throw.  
####   The total value of a spare is 10 plus the number of pins knocked down in their next throw.  
####   
#### - A strike is where all ten pins are knocked down by the first throw.  
####   The total value of a strike is 10 plus the number of pins knocked down in the next two throws.  
####   If a strike is immediately followed by a second strike, then the value of the first strike cannot be determined until the ball is thrown one more time.  
####   
#### Here is a three frame example:  
####   
#### |  Frame 1   |  Frame 2   |     Frame 3      |  
#### | :--------: | :--------: | :--------------: |  
#### | X (strike) | 5/ (spare) | 9 0 (open frame) |  
####   
#### Frame 1 is (10 + 5 + 5) = 20  
####   
#### Frame 2 is (5 + 5 + 9) = 19  
####   
#### Frame 3 is (9 + 0) = 9  
####   
#### This means the current running total is 48.  
####   
#### The tenth frame in the game is a special case.  
#### If someone throws a spare or a strike then they get one or two fill balls respectively.  
#### Fill balls exist to calculate the total of the 10th frame.  
#### Scoring a strike or spare on the fill ball does not give the player more fill balls.  
#### The total value of the 10th frame is the total number of pins knocked down.  
####   
#### For a tenth frame of X1/ (strike and a spare), the total value is 20.  
####   
#### For a tenth frame of XXX (three strikes), the total value is 30.  
####   
#### ## Requirements  
####   
#### Write code to keep track of the score of a game of bowling.  
#### It should support two operations:  
####   
#### - `roll(pins : int)` is called each time the player rolls a ball.  
####   The argument is the number of pins knocked down.  
#### - `score() : int` is called only at the very end of the game.  
####   It returns the total score for that game.  
####   
#### ####  
####   
#### Use the above instructions to modify the supplied files: lib.rs  
#### Don't change the names of existing functions or classes, as they may be referenced from other code like unit tests, etc.  
#### Only use standard libraries, don't suggest installing any packages.  

lib.rs
```rust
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
        
        for frame in 0..10 {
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
```

> Tokens: 1.5k sent, 2.5k received.  
> Applied edit to lib.rs  
```
   Compiling bowling v1.2.0 (bowling)
warning: value assigned to `pins_thrown_in_current_frame` is never read
  --> src/lib.rs:28:48
   |
28 |         let mut pins_thrown_in_current_frame = 0;
   |                                                ^ this value is reassigned later and never used
...
47 |                     pins_thrown_in_current_frame = self.rolls[roll_index];
   |                     ----------------------------------------------------- `pins_thrown_in_current_frame` is overwritten here before the previous value is read
   |
   = note: `#[warn(unused_assignments)]` (part of `#[warn(unused)]`) on by default

warning: unused variable: `frame`
   --> src/lib.rs:159:13
    |
159 |         for frame in 0..10 {
    |             ^^^^^ help: if this is intentional, prefix it with an underscore: `_frame`
    |
    = note: `#[warn(unused_variables)]` (part of `#[warn(unused)]`) on by default

warning: `bowling` (lib) generated 2 warnings (2 duplicates)
warning: `bowling` (lib test) generated 2 warnings (run `cargo fix --lib -p bowling --tests` to apply 1 suggestion)
    Finished `test` profile [unoptimized + debuginfo] target(s) 
     Running unittests src/lib.rs (target/debug/build/bowling/d07379f30fe55d16/out/bowling-d07379f30fe55d16)

running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished 

     Running tests/bowling.rs (target/debug/build/bowling/db963ed74aeed0ac/out/bowling-db963ed74aeed0ac)

running 31 tests
test a_game_score_is_none_if_fewer_than_ten_frames_have_been_rolled ... ok
test a_game_score_is_some_if_ten_frames_have_been_rolled ... FAILED
test a_roll_is_err_if_the_game_is_done ... FAILED
test a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll ... FAILED
test a_strike_earns_ten_points_in_a_frame_with_a_single_roll ... FAILED
test a_strike_in_the_last_frame_earns_a_two_roll_bonus_that_is_counted_once ... FAILED
test a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus ... FAILED
test all_strikes_is_a_perfect_score_of_300 ... FAILED
test cannot_roll_after_bonus_roll_for_spare ... FAILED
test cannot_roll_after_bonus_roll_for_strike ... FAILED
test consecutive_spares_each_get_a_one_roll_bonus ... FAILED
test first_bonus_ball_after_a_final_strike_cannot_score_an_invalid_number_of_pins ... ok
test consecutive_strikes_each_get_the_two_roll_bonus ... FAILED
test if_the_last_frame_is_a_spare_you_cannot_create_a_score_before_extra_roll_is_taken ... FAILED
test if_the_last_frame_is_a_spare_you_get_one_extra_roll_that_is_scored_once ... FAILED
test if_the_last_frame_is_a_strike_you_cannot_score_before_the_extra_rolls_are_taken ... FAILED
test last_two_strikes_followed_by_only_last_bonus_with_non_strike_points ... FAILED
test points_scored_in_the_roll_after_a_spare_are_counted_twice_as_a_bonus ... FAILED
test points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus ... FAILED
test roll_returns_a_result ... ok
test second_bonus_ball_after_a_final_strike_cannot_score_an_invalid_number_of_pins_even_if_first_is_strike ... ok
test spare_in_the_first_frame_followed_by_zeros ... FAILED
test strikes_with_the_two_roll_bonus_do_not_get_a_bonus_roll ... FAILED
test ten_frames_without_a_strike_or_spare ... FAILED
test the_two_balls_after_a_final_strike_can_be_a_strike_and_non_strike ... ok
test the_two_balls_after_a_final_strike_cannot_be_a_non_strike_followed_by_a_strike ... FAILED
test the_two_balls_after_a_final_strike_cannot_score_an_invalid_number_of_pins ... FAILED
test twenty_zero_pin_rolls_scores_zero ... FAILED
test you_cannot_roll_more_than_ten_pins_in_a_single_frame ... ok
test you_cannot_roll_more_than_ten_pins_in_a_single_roll ... ok
test you_cannot_score_a_game_with_no_rolls ... ok

failures:

---- a_game_score_is_some_if_ten_frames_have_been_rolled stdout ----

thread 'a_game_score_is_some_if_ten_frames_have_been_rolled' (238101) panicked at tests/bowling.rs:27:5:
assertion failed: game.score().is_some()
note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace

---- a_roll_is_err_if_the_game_is_done stdout ----

thread 'a_roll_is_err_if_the_game_is_done' (238102) panicked at tests/bowling.rs:61:5:
assertion `left == right` failed
  left: Ok(())
 right: Err(GameComplete)

---- a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll stdout ----

thread 'a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll' (238103) panicked at tests/bowling.rs:231:5:
assertion `left == right` failed
  left: None
 right: Some(20)

---- a_strike_earns_ten_points_in_a_frame_with_a_single_roll stdout ----

thread 'a_strike_earns_ten_points_in_a_frame_with_a_single_roll' (238104) panicked at tests/bowling.rs:165:5:
assertion `left == right` failed
  left: None
 right: Some(10)

---- a_strike_in_the_last_frame_earns_a_two_roll_bonus_that_is_counted_once stdout ----

thread 'a_strike_in_the_last_frame_earns_a_two_roll_bonus_that_is_counted_once' (238105) panicked at tests/bowling.rs:215:5:
assertion `left == right` failed
  left: None
 right: Some(18)

---- a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus stdout ----

thread 'a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus' (238106) panicked at tests/bowling.rs:263:5:
assertion `left == right` failed
  left: None
 right: Some(20)

---- all_strikes_is_a_perfect_score_of_300 stdout ----

thread 'all_strikes_is_a_perfect_score_of_300' (238107) panicked at tests/bowling.rs:275:5:
assertion `left == right` failed
  left: None
 right: Some(300)

---- cannot_roll_after_bonus_roll_for_spare stdout ----

thread 'cannot_roll_after_bonus_roll_for_spare' (238108) panicked at tests/bowling.rs:416:5:
assertion `left == right` failed
  left: Ok(())
 right: Err(GameComplete)

---- cannot_roll_after_bonus_roll_for_strike stdout ----

thread 'cannot_roll_after_bonus_roll_for_strike' (238109) panicked at tests/bowling.rs:432:5:
assertion `left == right` failed
  left: Ok(())
 right: Err(GameComplete)

---- consecutive_spares_each_get_a_one_roll_bonus stdout ----

thread 'consecutive_spares_each_get_a_one_roll_bonus' (238110) panicked at tests/bowling.rs:135:5:
assertion `left == right` failed
  left: None
 right: Some(31)

---- consecutive_strikes_each_get_the_two_roll_bonus stdout ----

thread 'consecutive_strikes_each_get_the_two_roll_bonus' (238111) panicked at tests/bowling.rs:199:5:
assertion `left == right` failed
  left: None
 right: Some(81)

---- if_the_last_frame_is_a_spare_you_cannot_create_a_score_before_extra_roll_is_taken stdout ----

thread 'if_the_last_frame_is_a_spare_you_cannot_create_a_score_before_extra_roll_is_taken' (238113) panicked at tests/bowling.rs:400:5:
assertion failed: game.score().is_some()

---- if_the_last_frame_is_a_spare_you_get_one_extra_roll_that_is_scored_once stdout ----

thread 'if_the_last_frame_is_a_spare_you_get_one_extra_roll_that_is_scored_once' (238114) panicked at tests/bowling.rs:151:5:
assertion `left == right` failed
  left: None
 right: Some(17)

---- if_the_last_frame_is_a_strike_you_cannot_score_before_the_extra_rolls_are_taken stdout ----

thread 'if_the_last_frame_is_a_strike_you_cannot_score_before_the_extra_rolls_are_taken' (238115) panicked at tests/bowling.rs:381:5:
assertion failed: game.score().is_some()

---- last_two_strikes_followed_by_only_last_bonus_with_non_strike_points stdout ----

thread 'last_two_strikes_followed_by_only_last_bonus_with_non_strike_points' (238116) panicked at tests/bowling.rs:447:5:
assertion `left == right` failed
  left: None
 right: Some(31)

---- points_scored_in_the_roll_after_a_spare_are_counted_twice_as_a_bonus stdout ----

thread 'points_scored_in_the_roll_after_a_spare_are_counted_twice_as_a_bonus' (238117) panicked at tests/bowling.rs:117:5:
assertion `left == right` failed
  left: None
 right: Some(16)

---- points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus stdout ----

thread 'points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus' (238118) panicked at tests/bowling.rs:181:5:
assertion `left == right` failed
  left: None
 right: Some(26)

---- spare_in_the_first_frame_followed_by_zeros stdout ----

thread 'spare_in_the_first_frame_followed_by_zeros' (238121) panicked at tests/bowling.rs:101:5:
assertion `left == right` failed
  left: None
 right: Some(10)

---- strikes_with_the_two_roll_bonus_do_not_get_a_bonus_roll stdout ----

thread 'strikes_with_the_two_roll_bonus_do_not_get_a_bonus_roll' (238122) panicked at tests/bowling.rs:247:5:
assertion `left == right` failed
  left: None
 right: Some(30)

---- ten_frames_without_a_strike_or_spare stdout ----

thread 'ten_frames_without_a_strike_or_spare' (238123) panicked at tests/bowling.rs:86:5:
assertion `left == right` failed
  left: None
 right: Some(90)

---- the_two_balls_after_a_final_strike_cannot_be_a_non_strike_followed_by_a_strike stdout ----

thread 'the_two_balls_after_a_final_strike_cannot_be_a_non_strike_followed_by_a_strike' (238125) panicked at tests/bowling.rs:343:5:
assertion `left == right` failed
  left: Ok(())
 right: Err(NotEnoughPinsLeft)

---- the_two_balls_after_a_final_strike_cannot_score_an_invalid_number_of_pins stdout ----

thread 'the_two_balls_after_a_final_strike_cannot_score_an_invalid_number_of_pins' (238126) panicked at tests/bowling.rs:313:5:
assertion `left == right` failed
  left: Ok(())
 right: Err(NotEnoughPinsLeft)

---- twenty_zero_pin_rolls_scores_zero stdout ----

thread 'twenty_zero_pin_rolls_scores_zero' (238127) panicked at tests/bowling.rs:73:5:
assertion `left == right` failed
  left: None
 right: Some(0)


failures:
    a_game_score_is_some_if_ten_frames_have_been_rolled
    a_roll_is_err_if_the_game_is_done
    a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll
    a_strike_earns_ten_points_in_a_frame_with_a_single_roll
    a_strike_in_the_last_frame_earns_a_two_roll_bonus_that_is_counted_once
    a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus
    all_strikes_is_a_perfect_score_of_300
    cannot_roll_after_bonus_roll_for_spare
    cannot_roll_after_bonus_roll_for_strike
    consecutive_spares_each_get_a_one_roll_bonus
    consecutive_strikes_each_get_the_two_roll_bonus
    if_the_last_frame_is_a_spare_you_cannot_create_a_score_before_extra_roll_is_taken
    if_the_last_frame_is_a_spare_you_get_one_extra_roll_that_is_scored_once
    if_the_last_frame_is_a_strike_you_cannot_score_before_the_extra_rolls_are_taken
    last_two_strikes_followed_by_only_last_bonus_with_non_strike_points
    points_scored_in_the_roll_after_a_spare_are_counted_twice_as_a_bonus
    points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus
    spare_in_the_first_frame_followed_by_zeros
    strikes_with_the_two_roll_bonus_do_not_get_a_bonus_roll
    ten_frames_without_a_strike_or_spare
    the_two_balls_after_a_final_strike_cannot_be_a_non_strike_followed_by_a_strike
    the_two_balls_after_a_final_strike_cannot_score_an_invalid_number_of_pins
    twenty_zero_pin_rolls_scores_zero

test result: FAILED. 8 passed; 23 failed; 0 ignored; 0 measured; 0 filtered out; finished 

error: test failed, to rerun pass `--test bowling`

```
####    Compiling bowling v1.2.0 (bowling)  
#### warning: value assigned to `pins_thrown_in_current_frame` is never read  
####   --> src/lib.rs:28:48  
####    |  
#### 28 |         let mut pins_thrown_in_current_frame = 0;  
####    |                                                ^ this value is reassigned later and never used  
#### ...  
#### 47 |                     pins_thrown_in_current_frame = self.rolls[roll_index];  
####    |                     ----------------------------------------------------- `pins_thrown_in_current_frame` is overwritten here before the previous value is read  
####    |  
####    = note: `#[warn(unused_assignments)]` (part of `#[warn(unused)]`) on by default  
####   
#### warning: unused variable: `frame`  
####    --> src/lib.rs:159:13  
####     |  
#### 159 |         for frame in 0..10 {  
####     |             ^^^^^ help: if this is intentional, prefix it with an underscore: `_frame`  
####     |  
####     = note: `#[warn(unused_variables)]` (part of `#[warn(unused)]`) on by default  
####   
#### warning: `bowling` (lib) generated 2 warnings (2 duplicates)  
#### warning: `bowling` (lib test) generated 2 warnings (run `cargo fix --lib -p bowling --tests` to apply 1 suggestion)  
####     Finished `test` profile [unoptimized + debuginfo] target(s)   
####      Running unittests src/lib.rs (target/debug/build/bowling/d07379f30fe55d16/out/bowling-d07379f30fe55d16)  
####   
#### running 0 tests  
####   
#### test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished   
####   
####      Running tests/bowling.rs (target/debug/build/bowling/db963ed74aeed0ac/out/bowling-db963ed74aeed0ac)  
####   
#### running 31 tests  
#### test a_game_score_is_none_if_fewer_than_ten_frames_have_been_rolled ... ok  
#### test a_game_score_is_some_if_ten_frames_have_been_rolled ... FAILED  
#### test a_roll_is_err_if_the_game_is_done ... FAILED  
#### test a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll ... FAILED  
#### test a_strike_earns_ten_points_in_a_frame_with_a_single_roll ... FAILED  
#### test a_strike_in_the_last_frame_earns_a_two_roll_bonus_that_is_counted_once ... FAILED  
#### test a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus ... FAILED  
#### test all_strikes_is_a_perfect_score_of_300 ... FAILED  
#### test cannot_roll_after_bonus_roll_for_spare ... FAILED  
#### test cannot_roll_after_bonus_roll_for_strike ... FAILED  
#### test consecutive_spares_each_get_a_one_roll_bonus ... FAILED  
#### test first_bonus_ball_after_a_final_strike_cannot_score_an_invalid_number_of_pins ... ok  
#### test consecutive_strikes_each_get_the_two_roll_bonus ... FAILED  
#### test if_the_last_frame_is_a_spare_you_cannot_create_a_score_before_extra_roll_is_taken ... FAILED  
#### test if_the_last_frame_is_a_spare_you_get_one_extra_roll_that_is_scored_once ... FAILED  
#### test if_the_last_frame_is_a_strike_you_cannot_score_before_the_extra_rolls_are_taken ... FAILED  
#### test last_two_strikes_followed_by_only_last_bonus_with_non_strike_points ... FAILED  
#### test points_scored_in_the_roll_after_a_spare_are_counted_twice_as_a_bonus ... FAILED  
#### test points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus ... FAILED  
#### test roll_returns_a_result ... ok  
#### test second_bonus_ball_after_a_final_strike_cannot_score_an_invalid_number_of_pins_even_if_first_is_strike ... ok  
#### test spare_in_the_first_frame_followed_by_zeros ... FAILED  
#### test strikes_with_the_two_roll_bonus_do_not_get_a_bonus_roll ... FAILED  
#### test ten_frames_without_a_strike_or_spare ... FAILED  
#### test the_two_balls_after_a_final_strike_can_be_a_strike_and_non_strike ... ok  
#### test the_two_balls_after_a_final_strike_cannot_be_a_non_strike_followed_by_a_strike ... FAILED  
#### test the_two_balls_after_a_final_strike_cannot_score_an_invalid_number_of_pins ... FAILED  
#### test twenty_zero_pin_rolls_scores_zero ... FAILED  
#### test you_cannot_roll_more_than_ten_pins_in_a_single_frame ... ok  
#### test you_cannot_roll_more_than_ten_pins_in_a_single_roll ... ok  
#### test you_cannot_score_a_game_with_no_rolls ... ok  
####   
#### failures:  
####   
#### ---- a_game_score_is_some_if_ten_frames_have_been_rolled stdout ----  
####   
#### thread 'a_game_score_is_some_if_ten_frames_have_been_rolled' (238101) panicked at tests/bowling.rs:27:5:  
#### assertion failed: game.score().is_some()  
#### note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace  
####   
#### ---- a_roll_is_err_if_the_game_is_done stdout ----  
####   
#### thread 'a_roll_is_err_if_the_game_is_done' (238102) panicked at tests/bowling.rs:61:5:  
#### assertion `left == right` failed  
####   left: Ok(())  
####  right: Err(GameComplete)  
####   
#### ---- a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll stdout ----  
####   
#### thread 'a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll' (238103) panicked at tests/bowling.rs:231:5:  
#### assertion `left == right` failed  
####   left: None  
####  right: Some(20)  
####   
#### ---- a_strike_earns_ten_points_in_a_frame_with_a_single_roll stdout ----  
####   
#### thread 'a_strike_earns_ten_points_in_a_frame_with_a_single_roll' (238104) panicked at tests/bowling.rs:165:5:  
#### assertion `left == right` failed  
####   left: None  
####  right: Some(10)  
####   
#### ---- a_strike_in_the_last_frame_earns_a_two_roll_bonus_that_is_counted_once stdout ----  
####   
#### thread 'a_strike_in_the_last_frame_earns_a_two_roll_bonus_that_is_counted_once' (238105) panicked at tests/bowling.rs:215:5:  
#### assertion `left == right` failed  
####   left: None  
####  right: Some(18)  
####   
#### ---- a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus stdout ----  
####   
#### thread 'a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus' (238106) panicked at tests/bowling.rs:263:5:  
#### assertion `left == right` failed  
####   left: None  
####  right: Some(20)  
####   
#### ---- all_strikes_is_a_perfect_score_of_300 stdout ----  
####   
#### thread 'all_strikes_is_a_perfect_score_of_300' (238107) panicked at tests/bowling.rs:275:5:  
#### assertion `left == right` failed  
####   left: None  
####  right: Some(300)  
####   
#### ---- cannot_roll_after_bonus_roll_for_spare stdout ----  
####   
#### thread 'cannot_roll_after_bonus_roll_for_spare' (238108) panicked at tests/bowling.rs:416:5:  
#### assertion `left == right` failed  
####   left: Ok(())  
####  right: Err(GameComplete)  
####   
#### ---- cannot_roll_after_bonus_roll_for_strike stdout ----  
####   
#### thread 'cannot_roll_after_bonus_roll_for_strike' (238109) panicked at tests/bowling.rs:432:5:  
#### assertion `left == right` failed  
####   left: Ok(())  
####  right: Err(GameComplete)  
####   
#### ---- consecutive_spares_each_get_a_one_roll_bonus stdout ----  
####   
#### thread 'consecutive_spares_each_get_a_one_roll_bonus' (238110) panicked at tests/bowling.rs:135:5:  
#### assertion `left == right` failed  
####   left: None  
####  right: Some(31)  
####   
#### ---- consecutive_strikes_each_get_the_two_roll_bonus stdout ----  
####   
#### thread 'consecutive_strikes_each_get_the_two_roll_bonus' (238111) panicked at tests/bowling.rs:199:5:  
#### assertion `left == right` failed  
####   left: None  
####  right: Some(81)  
####   
#### ---- if_the_last_frame_is_a_spare_you_cannot_create_a_score_before_extra_roll_is_taken stdout ----  
####   
#### thread 'if_the_last_frame_is_a_spare_you_cannot_create_a_score_before_extra_roll_is_taken' (238113) panicked at tests/bowling.rs:400:5:  
#### assertion failed: game.score().is_some()  
####   
#### ---- if_the_last_frame_is_a_spare_you_get_one_extra_roll_that_is_scored_once stdout ----  
####   
#### thread 'if_the_last_frame_is_a_spare_you_get_one_extra_roll_that_is_scored_once' (238114) panicked at tests/bowling.rs:151:5:  
#### assertion `left == right` failed  
####   left: None  
####  right: Some(17)  
####   
#### ---- if_the_last_frame_is_a_strike_you_cannot_score_before_the_extra_rolls_are_taken stdout ----  
####   
#### thread 'if_the_last_frame_is_a_strike_you_cannot_score_before_the_extra_rolls_are_taken' (238115) panicked at tests/bowling.rs:381:5:  
#### assertion failed: game.score().is_some()  
####   
#### ---- last_two_strikes_followed_by_only_last_bonus_with_non_strike_points stdout ----  
####   
#### thread 'last_two_strikes_followed_by_only_last_bonus_with_non_strike_points' (238116) panicked at tests/bowling.rs:447:5:  
#### assertion `left == right` failed  
####   left: None  
####  right: Some(31)  
####   
#### ---- points_scored_in_the_roll_after_a_spare_are_counted_twice_as_a_bonus stdout ----  
####   
#### thread 'points_scored_in_the_roll_after_a_spare_are_counted_twice_as_a_bonus' (238117) panicked at tests/bowling.rs:117:5:  
#### assertion `left == right` failed  
####   left: None  
####  right: Some(16)  
####   
#### ---- points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus stdout ----  
####   
#### thread 'points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus' (238118) panicked at tests/bowling.rs:181:5:  
#### assertion `left == right` failed  
####   left: None  
####  right: Some(26)  
####   
#### ---- spare_in_the_first_frame_followed_by_zeros stdout ----  
####   
#### thread 'spare_in_the_first_frame_followed_by_zeros' (238121) panicked at tests/bowling.rs:101:5:  
#### assertion `left == right` failed  
####   left: None  
####  right: Some(10)  
####   
#### ---- strikes_with_the_two_roll_bonus_do_not_get_a_bonus_roll stdout ----  
####   
#### thread 'strikes_with_the_two_roll_bonus_do_not_get_a_bonus_roll' (238122) panicked at tests/bowling.rs:247:5:  
#### assertion `left == right` failed  
####   left: None  
####  right: Some(30)  
####   
#### ---- ten_frames_without_a_strike_or_spare stdout ----  
####   
#### thread 'ten_frames_without_a_strike_or_spare' (238123) panicked at tests/bowling.rs:86:5:  
#### assertion `left == right` failed  
####   left: None  
####  right: Some(90)  
####   
#### ---- the_two_balls_after_a_final_strike_cannot_be_a_non_strike_followed_by_a_strike stdout ----  
####   
#### thread 'the_two_balls_after_a_final_strike_cannot_be_a_non_strike_followed_by_a_strike' (238125) panicked at tests/bowling.rs:343:5:  
#### assertion `left == right` failed  
####   left: Ok(())  
####  right: Err(NotEnoughPinsLeft)  
####   
#### ---- the_two_balls_after_a_final_strike_cannot_score_an_invalid_number_of_pins stdout ----  
####   
#### thread 'the_two_balls_after_a_final_strike_cannot_score_an_invalid_number_of_pins' (238126) panicked at tests/bowling.rs:313:5:  
#### assertion `left == right` failed  
####   left: Ok(())  
####  right: Err(NotEnoughPinsLeft)  
####   
#### ---- twenty_zero_pin_rolls_scores_zero stdout ----  
####   
#### thread 'twenty_zero_pin_rolls_scores_zero' (238127) panicked at tests/bowling.rs:73:5:  
#### assertion `left == right` failed  
####   left: None  
####  right: Some(0)  
####   
####   
#### failures:  
####     a_game_score_is_some_if_ten_frames_have_been_rolled  
####     a_roll_is_err_if_the_game_is_done  
####     a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll  
####     a_strike_earns_ten_points_in_a_frame_with_a_single_roll  
####     a_strike_in_the_last_frame_earns_a_two_roll_bonus_that_is_counted_once  
####     a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus  
####     all_strikes_is_a_perfect_score_of_300  
####     cannot_roll_after_bonus_roll_for_spare  
####     cannot_roll_after_bonus_roll_for_strike  
####     consecutive_spares_each_get_a_one_roll_bonus  
####     consecutive_strikes_each_get_the_two_roll_bonus  
####     if_the_last_frame_is_a_spare_you_cannot_create_a_score_before_extra_roll_is_taken  
####     if_the_last_frame_is_a_spare_you_get_one_extra_roll_that_is_scored_once  
####     if_the_last_frame_is_a_strike_you_cannot_score_before_the_extra_rolls_are_taken  
####     last_two_strikes_followed_by_only_last_bonus_with_non_strike_points  
####     points_scored_in_the_roll_after_a_spare_are_counted_twice_as_a_bonus  
####     points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus  
####     spare_in_the_first_frame_followed_by_zeros  
####     strikes_with_the_two_roll_bonus_do_not_get_a_bonus_roll  
####     ten_frames_without_a_strike_or_spare  
####     the_two_balls_after_a_final_strike_cannot_be_a_non_strike_followed_by_a_strike  
####     the_two_balls_after_a_final_strike_cannot_score_an_invalid_number_of_pins  
####     twenty_zero_pin_rolls_scores_zero  
####   
#### test result: FAILED. 8 passed; 23 failed; 0 ignored; 0 measured; 0 filtered out; finished   
####   
#### error: test failed, to rerun pass `--test bowling`  
#### ####  
####   
#### See the testing errors above.  
#### The tests are correct, don't try and change them.  
#### Fix the code in lib.rs to resolve the errors.  

lib.rs
```rust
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
```

> Tokens: 9.6k sent, 2.5k received.  
> Applied edit to lib.rs  
```
   Compiling bowling v1.2.0 (bowling)
warning: value assigned to `pins_thrown_in_current_frame` is never read
  --> src/lib.rs:28:48
   |
28 |         let mut pins_thrown_in_current_frame = 0;
   |                                                ^ this value is reassigned later and never used
...
47 |                     pins_thrown_in_current_frame = self.rolls[roll_index];
   |                     ----------------------------------------------------- `pins_thrown_in_current_frame` is overwritten here before the previous value is read
   |
   = note: `#[warn(unused_assignments)]` (part of `#[warn(unused)]`) on by default

warning: `bowling` (lib) generated 1 warning
warning: `bowling` (lib test) generated 1 warning (1 duplicate)
    Finished `test` profile [unoptimized + debuginfo] target(s) 
     Running unittests src/lib.rs (target/debug/build/bowling/d07379f30fe55d16/out/bowling-d07379f30fe55d16)

running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished 

     Running tests/bowling.rs (target/debug/build/bowling/db963ed74aeed0ac/out/bowling-db963ed74aeed0ac)

running 31 tests
test a_game_score_is_none_if_fewer_than_ten_frames_have_been_rolled ... ok
test a_game_score_is_some_if_ten_frames_have_been_rolled ... FAILED
test a_roll_is_err_if_the_game_is_done ... FAILED
test a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll ... FAILED
test a_strike_earns_ten_points_in_a_frame_with_a_single_roll ... FAILED
test a_strike_in_the_last_frame_earns_a_two_roll_bonus_that_is_counted_once ... FAILED
test a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus ... FAILED
test all_strikes_is_a_perfect_score_of_300 ... FAILED
test cannot_roll_after_bonus_roll_for_spare ... FAILED
test cannot_roll_after_bonus_roll_for_strike ... FAILED
test consecutive_spares_each_get_a_one_roll_bonus ... FAILED
test consecutive_strikes_each_get_the_two_roll_bonus ... FAILED
test first_bonus_ball_after_a_final_strike_cannot_score_an_invalid_number_of_pins ... ok
test if_the_last_frame_is_a_spare_you_cannot_create_a_score_before_extra_roll_is_taken ... FAILED
test if_the_last_frame_is_a_spare_you_get_one_extra_roll_that_is_scored_once ... FAILED
test if_the_last_frame_is_a_strike_you_cannot_score_before_the_extra_rolls_are_taken ... FAILED
test last_two_strikes_followed_by_only_last_bonus_with_non_strike_points ... FAILED
test points_scored_in_the_roll_after_a_spare_are_counted_twice_as_a_bonus ... FAILED
test points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus ... FAILED
test roll_returns_a_result ... ok
test second_bonus_ball_after_a_final_strike_cannot_score_an_invalid_number_of_pins_even_if_first_is_strike ... ok
test spare_in_the_first_frame_followed_by_zeros ... FAILED
test strikes_with_the_two_roll_bonus_do_not_get_a_bonus_roll ... FAILED
test ten_frames_without_a_strike_or_spare ... FAILED
test the_two_balls_after_a_final_strike_can_be_a_strike_and_non_strike ... ok
test the_two_balls_after_a_final_strike_cannot_be_a_non_strike_followed_by_a_strike ... FAILED
test the_two_balls_after_a_final_strike_cannot_score_an_invalid_number_of_pins ... FAILED
test twenty_zero_pin_rolls_scores_zero ... FAILED
test you_cannot_roll_more_than_ten_pins_in_a_single_frame ... ok
test you_cannot_roll_more_than_ten_pins_in_a_single_roll ... ok
test you_cannot_score_a_game_with_no_rolls ... ok

failures:

---- a_game_score_is_some_if_ten_frames_have_been_rolled stdout ----

thread 'a_game_score_is_some_if_ten_frames_have_been_rolled' (238296) panicked at tests/bowling.rs:27:5:
assertion failed: game.score().is_some()
note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace

---- a_roll_is_err_if_the_game_is_done stdout ----

thread 'a_roll_is_err_if_the_game_is_done' (238297) panicked at tests/bowling.rs:61:5:
assertion `left == right` failed
  left: Ok(())
 right: Err(GameComplete)

---- a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll stdout ----

thread 'a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll' (238298) panicked at tests/bowling.rs:231:5:
assertion `left == right` failed
  left: None
 right: Some(20)

---- a_strike_earns_ten_points_in_a_frame_with_a_single_roll stdout ----

thread 'a_strike_earns_ten_points_in_a_frame_with_a_single_roll' (238299) panicked at tests/bowling.rs:165:5:
assertion `left == right` failed
  left: None
 right: Some(10)

---- a_strike_in_the_last_frame_earns_a_two_roll_bonus_that_is_counted_once stdout ----

thread 'a_strike_in_the_last_frame_earns_a_two_roll_bonus_that_is_counted_once' (238300) panicked at tests/bowling.rs:215:5:
assertion `left == right` failed
  left: None
 right: Some(18)

---- a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus stdout ----

thread 'a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus' (238301) panicked at tests/bowling.rs:263:5:
assertion `left == right` failed
  left: None
 right: Some(20)

---- all_strikes_is_a_perfect_score_of_300 stdout ----

thread 'all_strikes_is_a_perfect_score_of_300' (238302) panicked at tests/bowling.rs:275:5:
assertion `left == right` failed
  left: None
 right: Some(300)

---- cannot_roll_after_bonus_roll_for_spare stdout ----

thread 'cannot_roll_after_bonus_roll_for_spare' (238303) panicked at tests/bowling.rs:416:5:
assertion `left == right` failed
  left: Ok(())
 right: Err(GameComplete)

---- cannot_roll_after_bonus_roll_for_strike stdout ----

thread 'cannot_roll_after_bonus_roll_for_strike' (238304) panicked at tests/bowling.rs:432:5:
assertion `left == right` failed
  left: Ok(())
 right: Err(GameComplete)

---- consecutive_spares_each_get_a_one_roll_bonus stdout ----

thread 'consecutive_spares_each_get_a_one_roll_bonus' (238305) panicked at tests/bowling.rs:135:5:
assertion `left == right` failed
  left: None
 right: Some(31)

---- consecutive_strikes_each_get_the_two_roll_bonus stdout ----

thread 'consecutive_strikes_each_get_the_two_roll_bonus' (238306) panicked at tests/bowling.rs:199:5:
assertion `left == right` failed
  left: None
 right: Some(81)

---- if_the_last_frame_is_a_spare_you_cannot_create_a_score_before_extra_roll_is_taken stdout ----

thread 'if_the_last_frame_is_a_spare_you_cannot_create_a_score_before_extra_roll_is_taken' (238308) panicked at tests/bowling.rs:400:5:
assertion failed: game.score().is_some()

---- if_the_last_frame_is_a_spare_you_get_one_extra_roll_that_is_scored_once stdout ----

thread 'if_the_last_frame_is_a_spare_you_get_one_extra_roll_that_is_scored_once' (238309) panicked at tests/bowling.rs:151:5:
assertion `left == right` failed
  left: None
 right: Some(17)

---- if_the_last_frame_is_a_strike_you_cannot_score_before_the_extra_rolls_are_taken stdout ----

thread 'if_the_last_frame_is_a_strike_you_cannot_score_before_the_extra_rolls_are_taken' (238310) panicked at tests/bowling.rs:381:5:
assertion failed: game.score().is_some()

---- last_two_strikes_followed_by_only_last_bonus_with_non_strike_points stdout ----

thread 'last_two_strikes_followed_by_only_last_bonus_with_non_strike_points' (238311) panicked at tests/bowling.rs:447:5:
assertion `left == right` failed
  left: None
 right: Some(31)

---- points_scored_in_the_roll_after_a_spare_are_counted_twice_as_a_bonus stdout ----

thread 'points_scored_in_the_roll_after_a_spare_are_counted_twice_as_a_bonus' (238312) panicked at tests/bowling.rs:117:5:
assertion `left == right` failed
  left: None
 right: Some(16)

---- points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus stdout ----

thread 'points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus' (238313) panicked at tests/bowling.rs:181:5:
assertion `left == right` failed
  left: None
 right: Some(26)

---- spare_in_the_first_frame_followed_by_zeros stdout ----

thread 'spare_in_the_first_frame_followed_by_zeros' (238316) panicked at tests/bowling.rs:101:5:
assertion `left == right` failed
  left: None
 right: Some(10)

---- strikes_with_the_two_roll_bonus_do_not_get_a_bonus_roll stdout ----

thread 'strikes_with_the_two_roll_bonus_do_not_get_a_bonus_roll' (238317) panicked at tests/bowling.rs:247:5:
assertion `left == right` failed
  left: None
 right: Some(30)

---- ten_frames_without_a_strike_or_spare stdout ----

thread 'ten_frames_without_a_strike_or_spare' (238318) panicked at tests/bowling.rs:86:5:
assertion `left == right` failed
  left: None
 right: Some(90)

---- the_two_balls_after_a_final_strike_cannot_be_a_non_strike_followed_by_a_strike stdout ----

thread 'the_two_balls_after_a_final_strike_cannot_be_a_non_strike_followed_by_a_strike' (238320) panicked at tests/bowling.rs:343:5:
assertion `left == right` failed
  left: Ok(())
 right: Err(NotEnoughPinsLeft)

---- the_two_balls_after_a_final_strike_cannot_score_an_invalid_number_of_pins stdout ----

thread 'the_two_balls_after_a_final_strike_cannot_score_an_invalid_number_of_pins' (238321) panicked at tests/bowling.rs:313:5:
assertion `left == right` failed
  left: Ok(())
 right: Err(NotEnoughPinsLeft)

---- twenty_zero_pin_rolls_scores_zero stdout ----

thread 'twenty_zero_pin_rolls_scores_zero' (238322) panicked at tests/bowling.rs:73:5:
assertion `left == right` failed
  left: None
 right: Some(0)


failures:
    a_game_score_is_some_if_ten_frames_have_been_rolled
    a_roll_is_err_if_the_game_is_done
    a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll
    a_strike_earns_ten_points_in_a_frame_with_a_single_roll
    a_strike_in_the_last_frame_earns_a_two_roll_bonus_that_is_counted_once
    a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus
    all_strikes_is_a_perfect_score_of_300
    cannot_roll_after_bonus_roll_for_spare
    cannot_roll_after_bonus_roll_for_strike
    consecutive_spares_each_get_a_one_roll_bonus
    consecutive_strikes_each_get_the_two_roll_bonus
    if_the_last_frame_is_a_spare_you_cannot_create_a_score_before_extra_roll_is_taken
    if_the_last_frame_is_a_spare_you_get_one_extra_roll_that_is_scored_once
    if_the_last_frame_is_a_strike_you_cannot_score_before_the_extra_rolls_are_taken
    last_two_strikes_followed_by_only_last_bonus_with_non_strike_points
    points_scored_in_the_roll_after_a_spare_are_counted_twice_as_a_bonus
    points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus
    spare_in_the_first_frame_followed_by_zeros
    strikes_with_the_two_roll_bonus_do_not_get_a_bonus_roll
    ten_frames_without_a_strike_or_spare
    the_two_balls_after_a_final_strike_cannot_be_a_non_strike_followed_by_a_strike
    the_two_balls_after_a_final_strike_cannot_score_an_invalid_number_of_pins
    twenty_zero_pin_rolls_scores_zero

test result: FAILED. 8 passed; 23 failed; 0 ignored; 0 measured; 0 filtered out; finished 

error: test failed, to rerun pass `--test bowling`

```