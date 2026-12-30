#include "dnd_character.h"
#include <algorithm>
#include <cmath>
#include <random>
#include <vector>

namespace dnd_character {

int modifier(int score) {
    return static_cast<int>(std::floor((score - 10) / 2.0));
}

int ability() {
    static const std::random_device rd;
    static const std::mt19937 gen(rd());
    std::uniform_int_distribution<> dis(1, 6);

    std::vector<int> rolls;
    rolls.reserve(4);
    for (int i = 0; i < 4; ++i) {
        rolls.push_back(dis(gen));
    }
    std::sort(rolls.begin(), rolls.end());
    return rolls[1] + rolls[2] + rolls[3];
}

Character roll() {
    Character character;
    
    character.strength = ability();
    character.dexterity = ability();
    character.constitution = ability();
    character.intelligence = ability();
    character.wisdom = ability();
    character.charisma = ability();

    character.hitpoints = 10 + modifier(character.constitution);

    return character;
}

}  // namespace dnd_character
