#include "yacht.h"
#include <algorithm>
#include <numeric>
#include <map>

namespace yacht {

int score(const std::vector<int>& dice, const std::string& category) {
    std::map<int, int> counts;
    for (int die : dice) {
        counts[die]++;
    }

    if (category == "ones") {
        return counts[1] * 1;
    }
    if (category == "twos") {
        return counts[2] * 2;
    }
    if (category == "threes") {
        return counts[3] * 3;
    }
    if (category == "fours") {
        return counts[4] * 4;
    }
    if (category == "fives") {
        return counts[5] * 5;
    }
    if (category == "sixes") {
        return counts[6] * 6;
    }
    if (category == "full house") {
        bool has_three = false;
        bool has_two = false;
        for (const auto& pair : counts) {
            if (pair.second == 3) has_three = true;
            if (pair.second == 2) has_two = true;
        }
        if (has_three && has_two) {
            return std::accumulate(dice.begin(), dice.end(), 0);
        }
        return 0;
    }
    if (category == "four of a kind") {
        for (const auto& pair : counts) {
            if (pair.second >= 4) {
                return pair.first * 4;
            }
        }
        return 0;
    }
    if (category == "little straight") {
        std::vector<int> sorted_dice = dice;
        std::sort(sorted_dice.begin(), sorted_dice.end());
        if (sorted_dice[0] == 1 && sorted_dice[1] == 2 && 
            sorted_dice[2] == 3 && sorted_dice[3] == 4 && 
            sorted_dice[4] == 5) {
            return 30;
        }
        return 0;
    }
    if (category == "big straight") {
        std::vector<int> sorted_dice = dice;
        std::sort(sorted_dice.begin(), sorted_dice.end());
        if (sorted_dice[0] == 2 && sorted_dice[1] == 3 && 
            sorted_dice[2] == 4 && sorted_dice[3] == 5 && 
            sorted_dice[4] == 6) {
            return 30;
        }
        return 0;
    }
    if (category == "choice") {
        return std::accumulate(dice.begin(), dice.end(), 0);
    }
    if (category == "yacht") {
        for (const auto& pair : counts) {
            if (pair.second == 5) {
                return 50;
            }
        }
        return 0;
    }
    
    return 0;
}

}  // namespace yacht
