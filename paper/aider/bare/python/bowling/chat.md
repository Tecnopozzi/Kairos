
# aider chat started at 2026-11-19 15:27:11

> Aider v0.86.3.dev+less  
> Model: openai/qwen3.6-35b-a3b with whole edit format  
> Git repo: none  
> Repo-map: disabled  
> Added bowling.py to the chat.  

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
#### # Instructions append  
####   
#### ## Exception messages  
####   
#### Sometimes it is necessary to [raise an exception](https://docs.python.org/3/tutorial/errors.html#raising-exceptions). When you do this, you should always include a **meaningful error message** to indicate what the source of the error is. This makes your code more readable and helps significantly with debugging. For situations where you know that the error source will be a certain type, you can choose to raise one of the [built in error types](https://docs.python.org/3/library/exceptions.html#base-classes), but should still include a meaningful message.  
####   
#### This particular exercise requires that you use the [raise statement](https://docs.python.org/3/reference/simple_stmts.html#the-raise-statement) to "throw" an error when the scoring or playing rules are not followed. The tests will only pass if you both `raise` the `exception` and include a message with it.  
####   
#### To raise a `ValueError` with a message, write the message as an argument to the `exception` type:  
####   
#### ```python  
#### # example when a bonus is attempted with an open frame  
#### raise IndexError("cannot throw bonus with an open tenth frame")  
####   
#### # example when fill balls are invalid  
#### raise ValueError("invalid fill balls")  
#### ```  
####   
#### ####  
####   
#### Use the above instructions to modify the supplied files: bowling.py  
#### Don't change the names of existing functions or classes, as they may be referenced from other code like unit tests, etc.  
#### Only use standard libraries, don't suggest installing any packages.  

bowling.py
```python
class BowlingGame:
    def __init__(self):
        self.rolls = []

    def roll(self, pins):
        if pins < 0 or pins > 10:
            raise ValueError("invalid fill balls")
        
        # Validate game state before adding a roll
        frames, is_game_over = self._get_frames_info()
        
        if is_game_over:
            raise IndexError("cannot throw bonus with an open tenth frame")
        
        # Check for invalid pins in a single roll (more than 10)
        # This is handled by the initial check, but let's be thorough about frame logic
        # Actually, pins > 10 is invalid for a single roll unless it's part of a strike/spare logic which is handled by frame accumulation.
        # But a single roll cannot be > 10.
        if pins > 10:
             raise ValueError("invalid fill balls")

        self.rolls.append(pins)

    def score(self):
        frames, is_game_over = self._get_frames_info()
        
        if not is_game_over:
            raise IndexError("score cannot be taken until the end of the game")
            
        total_score = 0
        roll_index = 0
        
        for i in range(10):
            if i < 9:
                # Frames 1-9
                if self.rolls[roll_index] == 10:
                    # Strike
                    total_score += 10 + self.rolls[roll_index+1] + self.rolls[roll_index+2]
                    roll_index += 1
                else:
                    # Open or Spare
                    frame_total = self.rolls[roll_index] + self.rolls[roll_index+1]
                    if frame_total == 10:
                        # Spare
                        total_score += 10 + self.rolls[roll_index+2]
                    else:
                        # Open
                        total_score += frame_total
                    roll_index += 2
            else:
                # 10th Frame
                # The 10th frame rolls are already in self.rolls
                # We just sum them up because the validation logic ensures they are valid
                # (e.g. if strike, 2 more rolls; if spare, 1 more roll; else 2 rolls)
                # But wait, simply summing might not be enough if we want to strictly follow scoring rules?
                # Actually, for the 10th frame, the score is just the sum of pins knocked down in those rolls.
                # The "fill balls" are just regular rolls added to the frame.
                # Let's verify:
                # X 1/ -> Rolls: 10, 1, 9. Sum = 20. Correct.
                # X X X -> Rolls: 10, 10, 10. Sum = 30. Correct.
                # 5 5 1 -> Rolls: 5, 5, 1. Sum = 11. Correct.
                
                # We need to identify which rolls belong to the 10th frame.
                # Since we process frames 1-9 sequentially, the remaining rolls are the 10th frame.
                for j in range(roll_index, len(self.rolls)):
                    total_score += self.rolls[j]
                    
        return total_score

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
            
        roll_index = 0
        frames_processed = 0
        
        while frames_processed < 10:
            if frames_processed < 9:
                if self.rolls[roll_index] == 10:
                    roll_index += 1
                else:
                    if roll_index + 1 >= len(self.rolls):
                        return frames_processed, False
                    roll_index += 2
                frames_processed += 1
            else:
                # 10th frame logic
                # Count rolls in 10th frame
                rolls_in_10th = len(self.rolls) - roll_index
                
                if rolls_in_10th == 0:
                    return frames_processed, False
                
                first_roll = self.rolls[roll_index]
                
                if rolls_in_10th == 1:
                    # Only first roll of 10th frame
                    return frames_processed, False
                
                if first_roll == 10:
                    # Strike in 10th frame
                    if rolls_in_10th == 2:
                        # Second roll thrown, but need third if second is strike or spare?
                        # No, if first is strike, you get 2 fill balls.
                        # If second is strike, you need third.
                        # If second is spare (e.g. 10, 9, 1), you need third.
                        # If second is open (e.g. 10, 5, 3), game is over.
                        second_roll = self.rolls[roll_index+1]
                        if second_roll == 10:
                            if rolls_in_10th == 3:
                                return frames_processed + 1, True
                            else:
                                return frames_processed, False
                        else:
                            if rolls_in_10th == 3:
                                return frames_processed + 1, True
                            else:
                                return frames_processed, False
                    else:
                        # rolls_in_10th >= 3
                        return frames_processed + 1, True
                else:
                    # Open or Spare in 10th frame
                    second_roll = self.rolls[roll_index+1]
                    if rolls_in_10th == 2:
                        # Only two rolls
                        if first_roll + second_roll == 10:
                            # Spare, need one more fill ball
                            return frames_processed, False
                        else:
                            # Open, game over
                            return frames_processed + 1, True
                    else:
                        # rolls_in_10th == 3
                        return frames_processed + 1, True
                        
        return 10, True
```

> Tokens: 1.6k sent, 1.4k received.  
> Applied edit to bowling.py  
```
============================= test session starts ==============================
platform linux -- Python 3.11.18, pytest-9.0.2, pluggy-1.6.0
rootdir: bowling
plugins: cov-7.0.0, env-1.6.0, anyio-4.12.1
collected 31 items

bowling_test.py .FFFFFF..FFFFFFFFFFFFF.FFFFFFFF                          [100%]

=================================== FAILURES ===================================
________ BowlingTest.test_a_spare_followed_by_zeros_is_worth_ten_points ________

self = <bowling_test.BowlingTest testMethod=test_a_spare_followed_by_zeros_is_worth_ten_points>

    def test_a_spare_followed_by_zeros_is_worth_ten_points(self):
        rolls = [6, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:31: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706194142190>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
_ BowlingTest.test_a_spare_in_the_last_frame_gets_a_one_roll_bonus_that_is_counted_once _

self = <bowling_test.BowlingTest testMethod=test_a_spare_in_the_last_frame_gets_a_one_roll_bonus_that_is_counted_once>

    def test_a_spare_in_the_last_frame_gets_a_one_roll_bonus_that_is_counted_once(self):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 7, 3, 7]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:46: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706194141f50>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
___ BowlingTest.test_a_strike_earns_ten_points_in_a_frame_with_a_single_roll ___

self = <bowling_test.BowlingTest testMethod=test_a_strike_earns_ten_points_in_a_frame_with_a_single_roll>

    def test_a_strike_earns_ten_points_in_a_frame_with_a_single_roll(self):
        rolls = [10, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:51: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e6e750>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
_ BowlingTest.test_a_strike_in_the_last_frame_gets_a_two_roll_bonus_that_is_counted_once _

self = <bowling_test.BowlingTest testMethod=test_a_strike_in_the_last_frame_gets_a_two_roll_bonus_that_is_counted_once>

    def test_a_strike_in_the_last_frame_gets_a_two_roll_bonus_that_is_counted_once(
        self,
    ):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 7, 1]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:70: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e90650>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
_ BowlingTest.test_a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus _

self = <bowling_test.BowlingTest testMethod=test_a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus>

    def test_a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus(
        self,
    ):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 7, 3, 10]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:92: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e4ad50>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
________________ BowlingTest.test_all_strikes_is_a_perfect_game ________________

self = <bowling_test.BowlingTest testMethod=test_all_strikes_is_a_perfect_game>

    def test_all_strikes_is_a_perfect_game(self):
        rolls = [10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:97: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x7061940df150>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
_ BowlingTest.test_bonus_roll_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points _

self = <bowling_test.BowlingTest testMethod=test_bonus_roll_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points>

    def test_bonus_roll_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points(
        self,
    ):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:122: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e64fd0>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
_ BowlingTest.test_bonus_roll_for_a_spare_in_the_last_frame_must_be_rolled_before_score_can_be_calculated _

self = <bowling_test.BowlingTest testMethod=test_bonus_roll_for_a_spare_in_the_last_frame_must_be_rolled_before_score_can_be_calculated>

    def test_bonus_roll_for_a_spare_in_the_last_frame_must_be_rolled_before_score_can_be_calculated(
        self,
    ):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 7, 3]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:195: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e48750>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
_ BowlingTest.test_bonus_rolls_for_a_strike_in_the_last_frame_must_be_rolled_before_score_can_be_calculated _

self = <bowling_test.BowlingTest testMethod=test_bonus_rolls_for_a_strike_in_the_last_frame_must_be_rolled_before_score_can_be_calculated>

    def test_bonus_rolls_for_a_strike_in_the_last_frame_must_be_rolled_before_score_can_be_calculated(
        self,
    ):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:179: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e987d0>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
_ BowlingTest.test_both_bonus_rolls_for_a_strike_in_the_last_frame_must_be_rolled_before_score_can_be_calculated _

self = <bowling_test.BowlingTest testMethod=test_both_bonus_rolls_for_a_strike_in_the_last_frame_must_be_rolled_before_score_can_be_calculated>

    def test_both_bonus_rolls_for_a_strike_in_the_last_frame_must_be_rolled_before_score_can_be_calculated(
        self,
    ):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 10]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:187: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e955d0>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
___________ BowlingTest.test_cannot_roll_after_bonus_roll_for_spare ____________

self = <bowling_test.BowlingTest testMethod=test_cannot_roll_after_bonus_roll_for_spare>

    def test_cannot_roll_after_bonus_roll_for_spare(self):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 7, 3, 2]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:201: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e43cd0>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
__________ BowlingTest.test_cannot_roll_after_bonus_rolls_for_strike ___________

self = <bowling_test.BowlingTest testMethod=test_cannot_roll_after_bonus_rolls_for_strike>

    def test_cannot_roll_after_bonus_rolls_for_strike(self):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 3, 2]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:207: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e4e590>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
_________ BowlingTest.test_cannot_roll_if_game_already_has_ten_frames __________

self = <bowling_test.BowlingTest testMethod=test_cannot_roll_if_game_already_has_ten_frames>

    def test_cannot_roll_if_game_already_has_ten_frames(self):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:171: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x7061941436d0>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
________ BowlingTest.test_consecutive_spares_each_get_a_one_roll_bonus _________

self = <bowling_test.BowlingTest testMethod=test_consecutive_spares_each_get_a_one_roll_bonus>

    def test_consecutive_spares_each_get_a_one_roll_bonus(self):
        rolls = [5, 5, 3, 7, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:41: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e9c490>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
_______ BowlingTest.test_consecutive_strikes_each_get_the_two_roll_bonus _______

self = <bowling_test.BowlingTest testMethod=test_consecutive_strikes_each_get_the_two_roll_bonus>

    def test_consecutive_strikes_each_get_the_two_roll_bonus(self):
        rolls = [10, 10, 10, 5, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:63: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e48dd0>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
_ BowlingTest.test_last_two_strikes_followed_by_only_last_bonus_with_non_strike_points _

self = <bowling_test.BowlingTest testMethod=test_last_two_strikes_followed_by_only_last_bonus_with_non_strike_points>

    def test_last_two_strikes_followed_by_only_last_bonus_with_non_strike_points(self):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 10, 0, 1]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:85: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e65e10>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
__ BowlingTest.test_points_scored_in_the_roll_after_a_spare_are_counted_twice __

self = <bowling_test.BowlingTest testMethod=test_points_scored_in_the_roll_after_a_spare_are_counted_twice>

    def test_points_scored_in_the_roll_after_a_spare_are_counted_twice(self):
        rolls = [6, 4, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:36: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e91fd0>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
_ BowlingTest.test_points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus _

self = <bowling_test.BowlingTest testMethod=test_points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus>

    def test_points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus(
        self,
    ):
        rolls = [10, 5, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:58: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e74890>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
_ BowlingTest.test_rolling_a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll _

self = <bowling_test.BowlingTest testMethod=test_rolling_a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll>

    def test_rolling_a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll(self):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 7, 3]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:75: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e4c810>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
_ BowlingTest.test_second_bonus_roll_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points _

self = <bowling_test.BowlingTest testMethod=test_second_bonus_roll_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points>

    def test_second_bonus_roll_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points(
        self,
    ):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 10]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:153: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706194106dd0>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
________ BowlingTest.test_should_be_able_to_score_a_game_with_all_zeros ________

self = <bowling_test.BowlingTest testMethod=test_should_be_able_to_score_a_game_with_all_zeros>

    def test_should_be_able_to_score_a_game_with_all_zeros(self):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:21: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e96790>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
__ BowlingTest.test_should_be_able_to_score_a_game_with_no_strikes_or_spares ___

self = <bowling_test.BowlingTest testMethod=test_should_be_able_to_score_a_game_with_no_strikes_or_spares>

    def test_should_be_able_to_score_a_game_with_no_strikes_or_spares(self):
        rolls = [3, 6, 3, 6, 3, 6, 3, 6, 3, 6, 3, 6, 3, 6, 3, 6, 3, 6, 3, 6]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:26: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e9e510>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
___ BowlingTest.test_strikes_with_the_two_roll_bonus_do_not_get_bonus_rolls ____

self = <bowling_test.BowlingTest testMethod=test_strikes_with_the_two_roll_bonus_do_not_get_bonus_rolls>

    def test_strikes_with_the_two_roll_bonus_do_not_get_bonus_rolls(self):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 10, 10]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:80: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e6cf90>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
_ BowlingTest.test_the_second_bonus_rolls_after_a_strike_in_the_last_frame_cannot_be_a_strike_if_the_first_one_is_not_a_strike _

self = <bowling_test.BowlingTest testMethod=test_the_second_bonus_rolls_after_a_strike_in_the_last_frame_cannot_be_a_strike_if_the_first_one_is_not_a_strike>

    def test_the_second_bonus_rolls_after_a_strike_in_the_last_frame_cannot_be_a_strike_if_the_first_one_is_not_a_strike(
        self,
    ):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 6]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:145: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e99dd0>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
_ BowlingTest.test_two_bonus_rolls_after_a_strike_in_the_last_frame_can_score_more_than_10_points_if_one_is_a_strike _

self = <bowling_test.BowlingTest testMethod=test_two_bonus_rolls_after_a_strike_in_the_last_frame_can_score_more_than_10_points_if_one_is_a_strike>

    def test_two_bonus_rolls_after_a_strike_in_the_last_frame_can_score_more_than_10_points_if_one_is_a_strike(
        self,
    ):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 10, 6]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:138: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706193e75990>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
_ BowlingTest.test_two_bonus_rolls_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points _

self = <bowling_test.BowlingTest testMethod=test_two_bonus_rolls_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points>

    def test_two_bonus_rolls_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points(
        self,
    ):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 5]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:130: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
bowling.py:10: in roll
    frames, is_game_over = self._get_frames_info()
                           ^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x706194142fd0>

    def _get_frames_info(self):
        """
        Helper to determine current game state and number of rolls used.
        Returns (frames_processed, is_game_over)
        """
        if not self.rolls:
            return 0, False
    
        roll_index = 0
        frames_processed = 0
    
        while frames_processed < 10:
            if frames_processed < 9:
>               if self.rolls[roll_index] == 10:
                   ^^^^^^^^^^^^^^^^^^^^^^
E               IndexError: list index out of range

bowling.py:83: IndexError
____ BowlingTest.test_two_rolls_in_a_frame_cannot_score_more_than_10_points ____

self = <bowling_test.BowlingTest testMethod=test_two_rolls_in_a_frame_cannot_score_more_than_10_points>

    def test_two_rolls_in_a_frame_cannot_score_more_than_10_points(self):
        rolls = [5]
        game = self.roll_new_game(rolls)
>       with self.assertRaisesWithMessage(Exception):
E       AssertionError: Exception not raised

bowling_test.py:115: AssertionError
=========================== short test summary info ============================
FAILED bowling_test.py::BowlingTest::test_a_spare_followed_by_zeros_is_worth_ten_points
FAILED bowling_test.py::BowlingTest::test_a_spare_in_the_last_frame_gets_a_one_roll_bonus_that_is_counted_once
FAILED bowling_test.py::BowlingTest::test_a_strike_earns_ten_points_in_a_frame_with_a_single_roll
FAILED bowling_test.py::BowlingTest::test_a_strike_in_the_last_frame_gets_a_two_roll_bonus_that_is_counted_once
FAILED bowling_test.py::BowlingTest::test_a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus
FAILED bowling_test.py::BowlingTest::test_all_strikes_is_a_perfect_game - Ind...
FAILED bowling_test.py::BowlingTest::test_bonus_roll_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points
FAILED bowling_test.py::BowlingTest::test_bonus_roll_for_a_spare_in_the_last_frame_must_be_rolled_before_score_can_be_calculated
FAILED bowling_test.py::BowlingTest::test_bonus_rolls_for_a_strike_in_the_last_frame_must_be_rolled_before_score_can_be_calculated
FAILED bowling_test.py::BowlingTest::test_both_bonus_rolls_for_a_strike_in_the_last_frame_must_be_rolled_before_score_can_be_calculated
FAILED bowling_test.py::BowlingTest::test_cannot_roll_after_bonus_roll_for_spare
FAILED bowling_test.py::BowlingTest::test_cannot_roll_after_bonus_rolls_for_strike
FAILED bowling_test.py::BowlingTest::test_cannot_roll_if_game_already_has_ten_frames
FAILED bowling_test.py::BowlingTest::test_consecutive_spares_each_get_a_one_roll_bonus
FAILED bowling_test.py::BowlingTest::test_consecutive_strikes_each_get_the_two_roll_bonus
FAILED bowling_test.py::BowlingTest::test_last_two_strikes_followed_by_only_last_bonus_with_non_strike_points
FAILED bowling_test.py::BowlingTest::test_points_scored_in_the_roll_after_a_spare_are_counted_twice
FAILED bowling_test.py::BowlingTest::test_points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus
FAILED bowling_test.py::BowlingTest::test_rolling_a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll
FAILED bowling_test.py::BowlingTest::test_second_bonus_roll_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points
FAILED bowling_test.py::BowlingTest::test_should_be_able_to_score_a_game_with_all_zeros
FAILED bowling_test.py::BowlingTest::test_should_be_able_to_score_a_game_with_no_strikes_or_spares
FAILED bowling_test.py::BowlingTest::test_strikes_with_the_two_roll_bonus_do_not_get_bonus_rolls
FAILED bowling_test.py::BowlingTest::test_the_second_bonus_rolls_after_a_strike_in_the_last_frame_cannot_be_a_strike_if_the_first_one_is_not_a_strike
FAILED bowling_test.py::BowlingTest::test_two_bonus_rolls_after_a_strike_in_the_last_frame_can_score_more_than_10_points_if_one_is_a_strike
FAILED bowling_test.py::BowlingTest::test_two_bonus_rolls_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points
FAILED bowling_test.py::BowlingTest::test_two_rolls_in_a_frame_cannot_score_more_than_10_points
========================= 27 failed, 4 passed  =========================

```
#### ============================= test session starts ==============================  
#### platform linux -- Python 3.11.18, pytest-9.0.2, pluggy-1.6.0  
#### rootdir: bowling  
#### plugins: cov-7.0.0, env-1.6.0, anyio-4.12.1  
#### collected 31 items  
####   
#### bowling_test.py .FFFFFF..FFFFFFFFFFFFF.FFFFFFFF                          [100%]  
####   
#### =================================== FAILURES ===================================  
#### ________ BowlingTest.test_a_spare_followed_by_zeros_is_worth_ten_points ________  
####   
#### self = <bowling_test.BowlingTest testMethod=test_a_spare_followed_by_zeros_is_worth_ten_points>  
####   
####     def test_a_spare_followed_by_zeros_is_worth_ten_points(self):  
####         rolls = [6, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:31:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706194142190>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### _ BowlingTest.test_a_spare_in_the_last_frame_gets_a_one_roll_bonus_that_is_counted_once _  
####   
#### self = <bowling_test.BowlingTest testMethod=test_a_spare_in_the_last_frame_gets_a_one_roll_bonus_that_is_counted_once>  
####   
####     def test_a_spare_in_the_last_frame_gets_a_one_roll_bonus_that_is_counted_once(self):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 7, 3, 7]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:46:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706194141f50>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### ___ BowlingTest.test_a_strike_earns_ten_points_in_a_frame_with_a_single_roll ___  
####   
#### self = <bowling_test.BowlingTest testMethod=test_a_strike_earns_ten_points_in_a_frame_with_a_single_roll>  
####   
####     def test_a_strike_earns_ten_points_in_a_frame_with_a_single_roll(self):  
####         rolls = [10, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:51:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e6e750>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### _ BowlingTest.test_a_strike_in_the_last_frame_gets_a_two_roll_bonus_that_is_counted_once _  
####   
#### self = <bowling_test.BowlingTest testMethod=test_a_strike_in_the_last_frame_gets_a_two_roll_bonus_that_is_counted_once>  
####   
####     def test_a_strike_in_the_last_frame_gets_a_two_roll_bonus_that_is_counted_once(  
####         self,  
####     ):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 7, 1]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:70:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e90650>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### _ BowlingTest.test_a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus _  
####   
#### self = <bowling_test.BowlingTest testMethod=test_a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus>  
####   
####     def test_a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus(  
####         self,  
####     ):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 7, 3, 10]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:92:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e4ad50>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### ________________ BowlingTest.test_all_strikes_is_a_perfect_game ________________  
####   
#### self = <bowling_test.BowlingTest testMethod=test_all_strikes_is_a_perfect_game>  
####   
####     def test_all_strikes_is_a_perfect_game(self):  
####         rolls = [10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:97:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x7061940df150>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### _ BowlingTest.test_bonus_roll_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points _  
####   
#### self = <bowling_test.BowlingTest testMethod=test_bonus_roll_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points>  
####   
####     def test_bonus_roll_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points(  
####         self,  
####     ):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:122:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e64fd0>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### _ BowlingTest.test_bonus_roll_for_a_spare_in_the_last_frame_must_be_rolled_before_score_can_be_calculated _  
####   
#### self = <bowling_test.BowlingTest testMethod=test_bonus_roll_for_a_spare_in_the_last_frame_must_be_rolled_before_score_can_be_calculated>  
####   
####     def test_bonus_roll_for_a_spare_in_the_last_frame_must_be_rolled_before_score_can_be_calculated(  
####         self,  
####     ):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 7, 3]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:195:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e48750>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### _ BowlingTest.test_bonus_rolls_for_a_strike_in_the_last_frame_must_be_rolled_before_score_can_be_calculated _  
####   
#### self = <bowling_test.BowlingTest testMethod=test_bonus_rolls_for_a_strike_in_the_last_frame_must_be_rolled_before_score_can_be_calculated>  
####   
####     def test_bonus_rolls_for_a_strike_in_the_last_frame_must_be_rolled_before_score_can_be_calculated(  
####         self,  
####     ):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:179:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e987d0>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### _ BowlingTest.test_both_bonus_rolls_for_a_strike_in_the_last_frame_must_be_rolled_before_score_can_be_calculated _  
####   
#### self = <bowling_test.BowlingTest testMethod=test_both_bonus_rolls_for_a_strike_in_the_last_frame_must_be_rolled_before_score_can_be_calculated>  
####   
####     def test_both_bonus_rolls_for_a_strike_in_the_last_frame_must_be_rolled_before_score_can_be_calculated(  
####         self,  
####     ):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 10]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:187:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e955d0>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### ___________ BowlingTest.test_cannot_roll_after_bonus_roll_for_spare ____________  
####   
#### self = <bowling_test.BowlingTest testMethod=test_cannot_roll_after_bonus_roll_for_spare>  
####   
####     def test_cannot_roll_after_bonus_roll_for_spare(self):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 7, 3, 2]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:201:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e43cd0>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### __________ BowlingTest.test_cannot_roll_after_bonus_rolls_for_strike ___________  
####   
#### self = <bowling_test.BowlingTest testMethod=test_cannot_roll_after_bonus_rolls_for_strike>  
####   
####     def test_cannot_roll_after_bonus_rolls_for_strike(self):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 3, 2]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:207:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e4e590>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### _________ BowlingTest.test_cannot_roll_if_game_already_has_ten_frames __________  
####   
#### self = <bowling_test.BowlingTest testMethod=test_cannot_roll_if_game_already_has_ten_frames>  
####   
####     def test_cannot_roll_if_game_already_has_ten_frames(self):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:171:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x7061941436d0>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### ________ BowlingTest.test_consecutive_spares_each_get_a_one_roll_bonus _________  
####   
#### self = <bowling_test.BowlingTest testMethod=test_consecutive_spares_each_get_a_one_roll_bonus>  
####   
####     def test_consecutive_spares_each_get_a_one_roll_bonus(self):  
####         rolls = [5, 5, 3, 7, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:41:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e9c490>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### _______ BowlingTest.test_consecutive_strikes_each_get_the_two_roll_bonus _______  
####   
#### self = <bowling_test.BowlingTest testMethod=test_consecutive_strikes_each_get_the_two_roll_bonus>  
####   
####     def test_consecutive_strikes_each_get_the_two_roll_bonus(self):  
####         rolls = [10, 10, 10, 5, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:63:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e48dd0>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### _ BowlingTest.test_last_two_strikes_followed_by_only_last_bonus_with_non_strike_points _  
####   
#### self = <bowling_test.BowlingTest testMethod=test_last_two_strikes_followed_by_only_last_bonus_with_non_strike_points>  
####   
####     def test_last_two_strikes_followed_by_only_last_bonus_with_non_strike_points(self):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 10, 0, 1]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:85:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e65e10>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### __ BowlingTest.test_points_scored_in_the_roll_after_a_spare_are_counted_twice __  
####   
#### self = <bowling_test.BowlingTest testMethod=test_points_scored_in_the_roll_after_a_spare_are_counted_twice>  
####   
####     def test_points_scored_in_the_roll_after_a_spare_are_counted_twice(self):  
####         rolls = [6, 4, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:36:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e91fd0>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### _ BowlingTest.test_points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus _  
####   
#### self = <bowling_test.BowlingTest testMethod=test_points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus>  
####   
####     def test_points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus(  
####         self,  
####     ):  
####         rolls = [10, 5, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:58:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e74890>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### _ BowlingTest.test_rolling_a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll _  
####   
#### self = <bowling_test.BowlingTest testMethod=test_rolling_a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll>  
####   
####     def test_rolling_a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll(self):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 7, 3]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:75:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e4c810>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### _ BowlingTest.test_second_bonus_roll_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points _  
####   
#### self = <bowling_test.BowlingTest testMethod=test_second_bonus_roll_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points>  
####   
####     def test_second_bonus_roll_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points(  
####         self,  
####     ):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 10]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:153:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706194106dd0>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### ________ BowlingTest.test_should_be_able_to_score_a_game_with_all_zeros ________  
####   
#### self = <bowling_test.BowlingTest testMethod=test_should_be_able_to_score_a_game_with_all_zeros>  
####   
####     def test_should_be_able_to_score_a_game_with_all_zeros(self):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:21:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e96790>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### __ BowlingTest.test_should_be_able_to_score_a_game_with_no_strikes_or_spares ___  
####   
#### self = <bowling_test.BowlingTest testMethod=test_should_be_able_to_score_a_game_with_no_strikes_or_spares>  
####   
####     def test_should_be_able_to_score_a_game_with_no_strikes_or_spares(self):  
####         rolls = [3, 6, 3, 6, 3, 6, 3, 6, 3, 6, 3, 6, 3, 6, 3, 6, 3, 6, 3, 6]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:26:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e9e510>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### ___ BowlingTest.test_strikes_with_the_two_roll_bonus_do_not_get_bonus_rolls ____  
####   
#### self = <bowling_test.BowlingTest testMethod=test_strikes_with_the_two_roll_bonus_do_not_get_bonus_rolls>  
####   
####     def test_strikes_with_the_two_roll_bonus_do_not_get_bonus_rolls(self):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 10, 10]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:80:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e6cf90>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### _ BowlingTest.test_the_second_bonus_rolls_after_a_strike_in_the_last_frame_cannot_be_a_strike_if_the_first_one_is_not_a_strike _  
####   
#### self = <bowling_test.BowlingTest testMethod=test_the_second_bonus_rolls_after_a_strike_in_the_last_frame_cannot_be_a_strike_if_the_first_one_is_not_a_strike>  
####   
####     def test_the_second_bonus_rolls_after_a_strike_in_the_last_frame_cannot_be_a_strike_if_the_first_one_is_not_a_strike(  
####         self,  
####     ):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 6]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:145:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e99dd0>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### _ BowlingTest.test_two_bonus_rolls_after_a_strike_in_the_last_frame_can_score_more_than_10_points_if_one_is_a_strike _  
####   
#### self = <bowling_test.BowlingTest testMethod=test_two_bonus_rolls_after_a_strike_in_the_last_frame_can_score_more_than_10_points_if_one_is_a_strike>  
####   
####     def test_two_bonus_rolls_after_a_strike_in_the_last_frame_can_score_more_than_10_points_if_one_is_a_strike(  
####         self,  
####     ):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 10, 6]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:138:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706193e75990>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### _ BowlingTest.test_two_bonus_rolls_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points _  
####   
#### self = <bowling_test.BowlingTest testMethod=test_two_bonus_rolls_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points>  
####   
####     def test_two_bonus_rolls_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points(  
####         self,  
####     ):  
####         rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 5]  
#### >       game = self.roll_new_game(rolls)  
####                ^^^^^^^^^^^^^^^^^^^^^^^^^  
####   
#### bowling_test.py:130:   
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
#### bowling_test.py:16: in roll_new_game  
####     game.roll(roll)  
#### bowling.py:10: in roll  
####     frames, is_game_over = self._get_frames_info()  
####                            ^^^^^^^^^^^^^^^^^^^^^^^  
#### _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _   
####   
#### self = <bowling.BowlingGame object at 0x706194142fd0>  
####   
####     def _get_frames_info(self):  
####         """  
####         Helper to determine current game state and number of rolls used.  
####         Returns (frames_processed, is_game_over)  
####         """  
####         if not self.rolls:  
####             return 0, False  
####       
####         roll_index = 0  
####         frames_processed = 0  
####       
####         while frames_processed < 10:  
####             if frames_processed < 9:  
#### >               if self.rolls[roll_index] == 10:  
####                    ^^^^^^^^^^^^^^^^^^^^^^  
#### E               IndexError: list index out of range  
####   
#### bowling.py:83: IndexError  
#### ____ BowlingTest.test_two_rolls_in_a_frame_cannot_score_more_than_10_points ____  
####   
#### self = <bowling_test.BowlingTest testMethod=test_two_rolls_in_a_frame_cannot_score_more_than_10_points>  
####   
####     def test_two_rolls_in_a_frame_cannot_score_more_than_10_points(self):  
####         rolls = [5]  
####         game = self.roll_new_game(rolls)  
#### >       with self.assertRaisesWithMessage(Exception):  
#### E       AssertionError: Exception not raised  
####   
#### bowling_test.py:115: AssertionError  
#### =========================== short test summary info ============================  
#### FAILED bowling_test.py::BowlingTest::test_a_spare_followed_by_zeros_is_worth_ten_points  
#### FAILED bowling_test.py::BowlingTest::test_a_spare_in_the_last_frame_gets_a_one_roll_bonus_that_is_counted_once  
#### FAILED bowling_test.py::BowlingTest::test_a_strike_earns_ten_points_in_a_frame_with_a_single_roll  
#### FAILED bowling_test.py::BowlingTest::test_a_strike_in_the_last_frame_gets_a_two_roll_bonus_that_is_counted_once  
#### FAILED bowling_test.py::BowlingTest::test_a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus  
#### FAILED bowling_test.py::BowlingTest::test_all_strikes_is_a_perfect_game - Ind...  
#### FAILED bowling_test.py::BowlingTest::test_bonus_roll_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points  
#### FAILED bowling_test.py::BowlingTest::test_bonus_roll_for_a_spare_in_the_last_frame_must_be_rolled_before_score_can_be_calculated  
#### FAILED bowling_test.py::BowlingTest::test_bonus_rolls_for_a_strike_in_the_last_frame_must_be_rolled_before_score_can_be_calculated  
#### FAILED bowling_test.py::BowlingTest::test_both_bonus_rolls_for_a_strike_in_the_last_frame_must_be_rolled_before_score_can_be_calculated  
#### FAILED bowling_test.py::BowlingTest::test_cannot_roll_after_bonus_roll_for_spare  
#### FAILED bowling_test.py::BowlingTest::test_cannot_roll_after_bonus_rolls_for_strike  
#### FAILED bowling_test.py::BowlingTest::test_cannot_roll_if_game_already_has_ten_frames  
#### FAILED bowling_test.py::BowlingTest::test_consecutive_spares_each_get_a_one_roll_bonus  
#### FAILED bowling_test.py::BowlingTest::test_consecutive_strikes_each_get_the_two_roll_bonus  
#### FAILED bowling_test.py::BowlingTest::test_last_two_strikes_followed_by_only_last_bonus_with_non_strike_points  
#### FAILED bowling_test.py::BowlingTest::test_points_scored_in_the_roll_after_a_spare_are_counted_twice  
#### FAILED bowling_test.py::BowlingTest::test_points_scored_in_the_two_rolls_after_a_strike_are_counted_twice_as_a_bonus  
#### FAILED bowling_test.py::BowlingTest::test_rolling_a_spare_with_the_two_roll_bonus_does_not_get_a_bonus_roll  
#### FAILED bowling_test.py::BowlingTest::test_second_bonus_roll_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points  
#### FAILED bowling_test.py::BowlingTest::test_should_be_able_to_score_a_game_with_all_zeros  
#### FAILED bowling_test.py::BowlingTest::test_should_be_able_to_score_a_game_with_no_strikes_or_spares  
#### FAILED bowling_test.py::BowlingTest::test_strikes_with_the_two_roll_bonus_do_not_get_bonus_rolls  
#### FAILED bowling_test.py::BowlingTest::test_the_second_bonus_rolls_after_a_strike_in_the_last_frame_cannot_be_a_strike_if_the_first_one_is_not_a_strike  
#### FAILED bowling_test.py::BowlingTest::test_two_bonus_rolls_after_a_strike_in_the_last_frame_can_score_more_than_10_points_if_one_is_a_strike  
#### FAILED bowling_test.py::BowlingTest::test_two_bonus_rolls_after_a_strike_in_the_last_frame_cannot_score_more_than_10_points  
#### FAILED bowling_test.py::BowlingTest::test_two_rolls_in_a_frame_cannot_score_more_than_10_points  
#### ========================= 27 failed, 4 passed  =========================  
#### ####  
####   
#### See the testing errors above.  
#### The tests are correct, don't try and change them.  
#### Fix the code in bowling.py to resolve the errors.  

To fix the issues, I will replace the existing `bowling.py` with a robust implementation that correctly handles the bowling game logic, including frame tracking, validation of rolls (checking for invalid pins, game state, and frame sums), and score calculation.

The previous implementation failed because `_get_frames_info` attempted to access array indices that didn't exist yet when the game was in progress (e.g., checking for a strike in frame 1 when only one roll had been made). The new implementation uses a state-machine approach to track the current frame and whether it's the first or second roll of that frame, ensuring valid transitions and correct validation.

bowling.py
```python
class BowlingGame:
    def __init__(self):
        self.rolls = []
        self.current_frame = 0
        self.first_roll_in_frame = True

    def roll(self, pins):
        if pins < 0:
            raise ValueError("invalid fill balls")
        if pins > 10:
            raise ValueError("invalid fill balls")

        if self.current_frame > 9:
            raise IndexError("cannot throw bonus with an open tenth frame")

        if self.current_frame == 9:
            # 10th Frame Logic
            if self.first_roll_in_frame:
                # First roll of 10th frame
                self.rolls.append(pins)
                if pins == 10:
                    self.first_roll_in_frame = True
                    self.current_frame = 9 # Stay in 10th frame
                else:
                    self.first_roll_in_frame = False
                    self.current_frame = 9
            else:
                # Second roll of 10th frame
                # Check if first roll was a strike
                if self.rolls[-1] == 10:
                    # Strike in 10th frame, this is the first fill ball
                    if pins > 10:
                        raise ValueError("invalid fill balls")
                    self.rolls.append(pins)
                    if pins == 10:
                        # Strike on fill ball, need one more
                        self.first_roll_in_frame = True
                    else:
                        self.first_roll_in_frame = False
                else:
                    # Open frame in 10th (or spare if sum is 10)
                    if self.rolls[-1] + pins > 10:
                        raise ValueError("invalid fill balls")
                    self.rolls.append(pins)
                    self.first_roll_in_frame = False
                
                # If we just completed the 10th frame (no more fill balls needed)
                # We need to check if the game is actually over.
                # If it was a strike (10, ...), we might still be playing.
                # If it was a spare (5, 5, ...), we might still be playing.
                # If it was open (5, 5), game is over.
                
                # Let's determine if game is over after this roll.
                # If current_frame is 9 and first_roll_in_frame is False, 
                # it means we just finished the second roll of the 10th frame.
                # However, if the first roll was a strike, we are now on the "second" roll 
                # which acts as a fill ball. If that fill ball was a strike, we need a third.
                
                # Actually, simpler logic:
                # If we are in 10th frame:
                # 1. First roll (index 0 in frame):
                #    - If Strike: Next is fill ball 1.
                #    - If Open: Next is second roll.
                # 2. Second roll (index 1 in frame) OR Fill Ball 1:
                #    - If previous was Strike (so this is Fill Ball 1):
                #       - If Strike: Next is Fill Ball 2.
                #       - If Open/Spare: Game Over.
                #    - If previous was Open (so this is Second Roll):
                #       - If Spare: Next is Fill Ball 1.
                #       - If Open: Game Over.
                # 3. Fill Ball 2:
                #    - Game Over.

                # Let's refine the state update based on what just happened.
                # We just appended a roll.
                
                # Check if game is over
                if self._is_game_over():
                    self.current_frame = 10 # Mark as done
                else:
                    # If we are still playing, ensure we are in frame 9
                    self.current_frame = 9
                    
        else:
            # Frames 1-9
            if self.first_roll_in_frame:
                self.rolls.append(pins)
                if pins == 10:
                    self.first_roll_in_frame = True
                    self.current_frame += 1
                else:
                    self.first_roll_in_frame = False
            else:
                # Second roll of frame
                if self.rolls[-1] + pins > 10:
                    raise ValueError("invalid fill balls")
                self.rolls.append(pins)
                self.first_roll_in_frame = True
                self.current_frame += 1

    def score(self):
        if not self._is_game_over():
            raise IndexError("score cannot be taken until the end of the game")
        
        total_score = 0
        roll_index = 0
        
        for i in range(10):
            if self.rolls[roll_index] == 10:
                # Strike
                total_score += 10 + self.rolls[roll_index+1] + self.rolls[roll_index+2]
                roll_index += 1
            else:
                # Open or Spare
                frame_sum = self.rolls[roll_index] + self.rolls[roll_index+1]
                if frame_sum == 10:
                    # Spare
                    total_score += 10 + self.rolls[roll_index+2]
                else:
                    # Open
                    total_score += frame_sum
                roll_index += 2
                
        return total_score

    def _is_game_over(self):
        if self.current_frame > 9:
            return True
        
        if self.current_frame < 9:
            return False
            
        # We are in the 10th frame (index 9)
        # Check if enough rolls have been made to finish the game
        
        # Count rolls in 10th frame
        # Rolls 0-17 are frames 1-9 (18 rolls max if all strikes? No. 9 frames. 
        # If all strikes: 9 rolls for first 9 frames.
        # If all open: 18 rolls for first 9 frames.
        
        # Let's count how many rolls are in the 10th frame specifically.
        # We can iterate through frames 1-9 to see how many rolls they consumed.
        
        rolls_used = 0
        for i in range(9):
            if self.rolls[rolls_used] == 10:
                rolls_used += 1
            else:
                rolls_used += 2
        
        rolls_in_10th = len(self.rolls) - rolls_used
        
        if rolls_in_10th == 0:
            return False
        if rolls_in_10th == 1:
            return False
        
        # 2 or 3 rolls in 10th frame
        first_roll = self.rolls[rolls_used]
        
        if first_roll == 10:
            # Strike in 10th. Needs 2 more rolls if second is strike, else 1 more if second is not strike?
            # No. Strike gives 2 fill balls.
            # If 2 rolls total in 10th: Not over (need 3rd if 2nd is strike, or 3rd if 2nd is spare? No, spare is 2 pins.
            # Wait. Strike (10). Next roll (X). If X is 10, need 3rd. If X is <10, game over?
            # No. If X is <10, game is over.
            # If X is 10, game is NOT over (need 3rd).
            
            if rolls_in_10th == 2:
                second_roll = self.rolls[rolls_used+1]
                if second_roll == 10:
                    return False # Need 3rd roll
                else:
                    return True # Game over
            else:
                # rolls_in_10th == 3
                return True
        else:
            # Open or Spare in 10th
            if rolls_in_10th == 2:
                if first_roll + self.rolls[rolls_used+1] == 10:
                    return False # Spare, need 3rd roll
                else:
                    return True # Open, game over
            else:
                # rolls_in_10th == 3
                return True
```

> Tokens: 18k sent, 2.0k received.  
> Applied edit to bowling.py  
```
============================= test session starts ==============================
platform linux -- Python 3.11.18, pytest-9.0.2, pluggy-1.6.0
rootdir: bowling
plugins: cov-7.0.0, env-1.6.0, anyio-4.12.1
collected 31 items

bowling_test.py .....F.........................                          [100%]

=================================== FAILURES ===================================
_ BowlingTest.test_a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus _

self = <bowling_test.BowlingTest testMethod=test_a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus>

    def test_a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus(
        self,
    ):
        rolls = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 7, 3, 10]
>       game = self.roll_new_game(rolls)
               ^^^^^^^^^^^^^^^^^^^^^^^^^

bowling_test.py:92: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
bowling_test.py:16: in roll_new_game
    game.roll(roll)
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

self = <bowling.BowlingGame object at 0x758ce515ed10>, pins = 10

    def roll(self, pins):
        if pins < 0:
            raise ValueError("invalid fill balls")
        if pins > 10:
            raise ValueError("invalid fill balls")
    
        if self.current_frame > 9:
            raise IndexError("cannot throw bonus with an open tenth frame")
    
        if self.current_frame == 9:
            # 10th Frame Logic
            if self.first_roll_in_frame:
                # First roll of 10th frame
                self.rolls.append(pins)
                if pins == 10:
                    self.first_roll_in_frame = True
                    self.current_frame = 9 # Stay in 10th frame
                else:
                    self.first_roll_in_frame = False
                    self.current_frame = 9
            else:
                # Second roll of 10th frame
                # Check if first roll was a strike
                if self.rolls[-1] == 10:
                    # Strike in 10th frame, this is the first fill ball
                    if pins > 10:
                        raise ValueError("invalid fill balls")
                    self.rolls.append(pins)
                    if pins == 10:
                        # Strike on fill ball, need one more
                        self.first_roll_in_frame = True
                    else:
                        self.first_roll_in_frame = False
                else:
                    # Open frame in 10th (or spare if sum is 10)
                    if self.rolls[-1] + pins > 10:
>                       raise ValueError("invalid fill balls")
E                       ValueError: invalid fill balls

bowling.py:43: ValueError
=========================== short test summary info ============================
FAILED bowling_test.py::BowlingTest::test_a_strike_with_the_one_roll_bonus_after_a_spare_in_the_last_frame_does_not_get_a_bonus
========================= 1 failed, 30 passed  =========================

```