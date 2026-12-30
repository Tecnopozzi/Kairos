//
// This is only a SKELETON file for the 'Bowling' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class Bowling {
  constructor() {
    this._rolls = [];
    this._gameOver = false;
  }

  roll(pins) {
    if (this._gameOver) {
      throw new Error('Cannot roll after game is over');
    }
    if (pins < 0) {
      throw new Error('Negative roll is invalid');
    }
    if (pins > 10) {
      throw new Error('Pin count exceeds pins on the lane');
    }

    this._rolls.push(pins);
    this._checkGameEnd();
  }

  score() {
    if (!this._gameOver) {
      throw new Error('Score cannot be taken until the end of the game');
    }
    return this._calculateScore();
  }

  _checkGameEnd() {
    let frameCount = 0;
    let rollIndex = 0;
    let isStrike = false;

    // Simulate the game to see if it's complete
    while (frameCount < 10) {
      if (rollIndex >= this._rolls.length) {
        return; // Not enough rolls yet
      }

      if (this._rolls[rollIndex] === 10) {
        // Strike
        if (frameCount === 9) {
          // 10th frame strike
          // Needs 2 more rolls (fill balls)
          if (rollIndex + 2 >= this._rolls.length) {
            return;
          }
          // Check if fill balls are valid
          // If first fill ball is a strike, need another one
          if (this._rolls[rollIndex + 1] === 10) {
             if (rollIndex + 3 > this._rolls.length) {
               return;
             }
          }
          // If not a strike, sum of fill balls must be <= 10
          if (this._rolls[rollIndex + 1] !== 10) {
             if (this._rolls[rollIndex + 1] + this._rolls[rollIndex + 2] > 10) {
               throw new Error('Pin count exceeds pins on the lane');
             }
          }
          this._gameOver = true;
          return;
        } else {
          frameCount++;
          rollIndex++;
        }
      } else {
        // Open frame or spare
        if (rollIndex + 1 >= this._rolls.length) {
          return; // Not enough rolls for second throw
        }
        
        if (frameCount === 9) {
          // 10th frame
          let firstThrow = this._rolls[rollIndex];
          let secondThrow = this._rolls[rollIndex + 1];
          
          if (firstThrow === 10) {
             // Already handled strike case above? No, this is non-strike first throw.
             // Wait, if first throw is 10, it goes to strike branch.
             // So here firstThrow < 10.
             if (firstThrow + secondThrow === 10) {
               // Spare, need one more fill ball
               if (rollIndex + 2 >= this._rolls.length) {
                 return;
               }
               // Fill ball is just one roll, no further validation needed for count
               this._gameOver = true;
               return;
             } else {
               // Open frame, game over
               this._gameOver = true;
               return;
             }
          } else {
             // First throw was not a strike
             if (firstThrow + secondThrow > 10) {
               throw new Error('Pin count exceeds pins on the lane');
             }
             if (firstThrow + secondThrow === 10) {
               // Spare, need one more fill ball
               if (rollIndex + 2 >= this._rolls.length) {
                 return;
               }
               this._gameOver = true;
               return;
             } else {
               // Open frame, game over
               this._gameOver = true;
               return;
             }
          }
        } else {
          // Normal frame
          if (this._rolls[rollIndex] + this._rolls[rollIndex + 1] > 10) {
            throw new Error('Pin count exceeds pins on the lane');
          }
          frameCount++;
          rollIndex += 2;
        }
      }
    }
  }

  _calculateScore() {
    let score = 0;
    let rollIndex = 0;

    for (let frame = 0; frame < 10; frame++) {
      if (this._rolls[rollIndex] === 10) {
        // Strike
        score += 10 + this._rolls[rollIndex + 1] + this._rolls[rollIndex + 2];
        rollIndex++;
      } else if (this._rolls[rollIndex] + this._rolls[rollIndex + 1] === 10) {
        // Spare
        score += 10 + this._rolls[rollIndex + 2];
        rollIndex += 2;
      } else {
        // Open frame
        score += this._rolls[rollIndex] + this._rolls[rollIndex + 1];
        rollIndex += 2;
      }
    }
    return score;
  }
}
