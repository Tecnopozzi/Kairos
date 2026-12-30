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
