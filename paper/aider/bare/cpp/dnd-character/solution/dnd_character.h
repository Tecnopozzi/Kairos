#pragma once

#include <random>

namespace dnd_character {

struct Character {
    int strength = 0;
    int dexterity = 0;
    int constitution = 0;
    int intelligence = 0;
    int wisdom = 0;
    int charisma = 0;
    int hitpoints = 0;
};

int modifier(int score);
int ability();
Character roll();

}  // namespace dnd_character
