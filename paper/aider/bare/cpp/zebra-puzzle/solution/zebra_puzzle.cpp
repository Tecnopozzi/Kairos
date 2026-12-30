#include "zebra_puzzle.h"
#include <algorithm>
#include <array>
#include <vector>

namespace zebra_puzzle {

namespace {
    enum class Color {
        Red,
        Ivory,
        Green,
        Blue,
        Yellow
    };

    enum class Nationality {
        Englishman,
        Spaniard,
        Ukrainian,
        Norwegian,
        Japanese
    };

    enum class Pet {
        Dog,
        Snail,
        Fox,
        Horse,
        Zebra
    };

    enum class Drink {
        Tea,
        Coffee,
        Milk,
        OrangeJuice,
        Water
    };

    enum class Hobby {
        Dancing,
        Painter,
        Reading,
        Football,
        Chess
    };

    std::string nationality_to_string(Nationality n) {
        switch (n) {
            case Nationality::Englishman: return "Englishman";
            case Nationality::Spaniard: return "Spaniard";
            case Nationality::Ukrainian: return "Ukrainian";
            case Nationality::Norwegian: return "Norwegian";
            case Nationality::Japanese: return "Japanese";
        }
        return "";
    }

    struct House {
        Color color;
        Nationality nationality;
        Pet pet;
        Drink drink;
        Hobby hobby;
    };

    Solution solve_impl() {
        std::vector<Color> colors = {Color::Red, Color::Ivory, Color::Green, Color::Blue, Color::Yellow};
        std::vector<Nationality> nationalities = {Nationality::Englishman, Nationality::Spaniard, Nationality::Ukrainian, Nationality::Norwegian, Nationality::Japanese};
        std::vector<Pet> pets = {Pet::Dog, Pet::Snail, Pet::Fox, Pet::Horse, Pet::Zebra};
        std::vector<Drink> drinks = {Drink::Tea, Drink::Coffee, Drink::Milk, Drink::OrangeJuice, Drink::Water};
        std::vector<Hobby> hobbies = {Hobby::Dancing, Hobby::Painter, Hobby::Reading, Hobby::Football, Hobby::Chess};

        // Optimization:
        // 10. Norwegian is in house 0.
        // 15. Norwegian is next to blue house -> House 1 is Blue.
        // 6. Green is immediately to the right of Ivory.
        //    Possible positions for (Ivory, Green): (0,1), (1,2), (2,3), (3,4).
        //    Since House 1 is Blue, (0,1) is invalid (Green would be Blue).
        //    (1,2) is invalid (Ivory would be Blue).
        //    So (Ivory, Green) can be (2,3) or (3,4).
        
        // Nationalities: Norwegian is fixed at index 0.
        // Colors: House 1 is Blue.
        
        std::vector<Nationality> other_nationalities = {Nationality::Englishman, Nationality::Spaniard, Nationality::Ukrainian, Nationality::Japanese};
        
        std::vector<Color> other_colors = {Color::Red, Color::Ivory, Color::Green, Color::Yellow};
        
        do {
            std::array<House, 5> houses;
            
            // Set fixed nationalities
            houses[0].nationality = Nationality::Norwegian;
            
            // Set fixed color for house 1
            houses[1].color = Color::Blue;
            
            // Permute other colors
            int color_idx = 0;
            houses[0].color = other_colors[color_idx++];
            houses[2].color = other_colors[color_idx++];
            houses[3].color = other_colors[color_idx++];
            houses[4].color = other_colors[color_idx];
            
            // Check Ivory/Green constraint
            bool iv_green_ok = false;
            for (int i = 0; i < 4; ++i) {
                if (houses[i].color == Color::Ivory && houses[i+1].color == Color::Green) {
                    iv_green_ok = true;
                    break;
                }
            }
            if (!iv_green_ok) continue;

            // Check Englishman/Red constraint
            bool eng_red = false;
            for (int i = 0; i < 5; ++i) {
                if (houses[i].nationality == Nationality::Englishman && houses[i].color == Color::Red) {
                    eng_red = true;
                    break;
                }
            }
            if (!eng_red) continue;

            // Now permute nationalities for houses 1-4
            std::vector<Nationality> perm_nat = other_nationalities;
            do {
                houses[1].nationality = perm_nat[0];
                houses[2].nationality = perm_nat[1];
                houses[3].nationality = perm_nat[2];
                houses[4].nationality = perm_nat[3];

                // Now permute drinks
                std::vector<Drink> perm_drinks = {Drink::Tea, Drink::Coffee, Drink::Milk, Drink::OrangeJuice, Drink::Water};
                do {
                    for (int i = 0; i < 5; ++i) {
                        houses[i].drink = perm_drinks[i];
                    }

                    // Check Milk in middle
                    if (houses[2].drink != Drink::Milk) continue;

                    // Check Green/Coffee
                    bool green_coffee = false;
                    for (int i = 0; i < 5; ++i) {
                        if (houses[i].color == Color::Green && houses[i].drink == Drink::Coffee) {
                            green_coffee = true;
                            break;
                        }
                    }
                    if (!green_coffee) continue;

                    // Check Ukrainian/Tea
                    bool ukrainian_tea = false;
                    for (int i = 0; i < 5; ++i) {
                        if (houses[i].nationality == Nationality::Ukrainian && houses[i].drink == Drink::Tea) {
                            ukrainian_tea = true;
                            break;
                        }
                    }
                    if (!ukrainian_tea) continue;

                    // Now permute hobbies
                    std::vector<Hobby> perm_hobbies = {Hobby::Dancing, Hobby::Painter, Hobby::Reading, Hobby::Football, Hobby::Chess};
                    do {
                        for (int i = 0; i < 5; ++i) {
                            houses[i].hobby = perm_hobbies[i];
                        }

                        // Check Yellow/Painter
                        bool yellow_painter = false;
                        for (int i = 0; i < 5; ++i) {
                            if (houses[i].color == Color::Yellow && houses[i].hobby == Hobby::Painter) {
                                yellow_painter = true;
                                break;
                            }
                        }
                        if (!yellow_painter) continue;

                        // Check Football/OrangeJuice
                        bool football_orange = false;
                        for (int i = 0; i < 5; ++i) {
                            if (houses[i].hobby == Hobby::Football && houses[i].drink == Drink::OrangeJuice) {
                                football_orange = true;
                                break;
                            }
                        }
                        if (!football_orange) continue;

                        // Check Japanese/Chess
                        bool japanese_chess = false;
                        for (int i = 0; i < 5; ++i) {
                            if (houses[i].nationality == Nationality::Japanese && houses[i].hobby == Hobby::Chess) {
                                japanese_chess = true;
                                break;
                            }
                        }
                        if (!japanese_chess) continue;

                        // Now permute pets
                        std::vector<Pet> perm_pets = {Pet::Dog, Pet::Snail, Pet::Fox, Pet::Horse, Pet::Zebra};
                        do {
                            for (int i = 0; i < 5; ++i) {
                                houses[i].pet = perm_pets[i];
                            }

                            // Check Spaniard/Dog
                            bool spaniard_dog = false;
                            for (int i = 0; i < 5; ++i) {
                                if (houses[i].nationality == Nationality::Spaniard && houses[i].pet == Pet::Dog) {
                                    spaniard_dog = true;
                                    break;
                                }
                            }
                            if (!spaniard_dog) continue;

                            // Check Snail/Dancing
                            bool snail_dancing = false;
                            for (int i = 0; i < 5; ++i) {
                                if (houses[i].pet == Pet::Snail && houses[i].hobby == Hobby::Dancing) {
                                    snail_dancing = true;
                                    break;
                                }
                            }
                            if (!snail_dancing) continue;

                            // Check Reading/Fox adjacency
                            bool reading_fox = false;
                            for (int i = 0; i < 5; ++i) {
                                if (houses[i].hobby == Hobby::Reading) {
                                    if (i > 0 && houses[i-1].pet == Pet::Fox) reading_fox = true;
                                    if (i < 4 && houses[i+1].pet == Pet::Fox) reading_fox = true;
                                }
                            }
                            if (!reading_fox) continue;

                            // Check Painter/Horse adjacency
                            bool painter_horse = false;
                            for (int i = 0; i < 5; ++i) {
                                if (houses[i].hobby == Hobby::Painter) {
                                    if (i > 0 && houses[i-1].pet == Pet::Horse) painter_horse = true;
                                    if (i < 4 && houses[i+1].pet == Pet::Horse) painter_horse = true;
                                }
                            }
                            if (!painter_horse) continue;

                            // If we got here, all constraints are satisfied
                            Solution sol;
                            // Find who drinks water
                            for (int i = 0; i < 5; ++i) {
                                if (houses[i].drink == Drink::Water) {
                                    sol.drinks_water = nationality_to_string(houses[i].nationality);
                                    break;
                                }
                            }
                            // Find who owns zebra
                            for (int i = 0; i < 5; ++i) {
                                if (houses[i].pet == Pet::Zebra) {
                                    sol.owns_zebra = nationality_to_string(houses[i].nationality);
                                    break;
                                }
                            }
                            return sol;

                        } while (std::next_permutation(perm_pets.begin(), perm_pets.end()));

                    } while (std::next_permutation(perm_hobbies.begin(), perm_hobbies.end()));

                } while (std::next_permutation(perm_drinks.begin(), perm_drinks.end()));

            } while (std::next_permutation(perm_nat.begin(), perm_nat.end()));

        } while (std::next_permutation(other_colors.begin(), other_colors.end()));

        return Solution{"", ""};
    }
}

Solution solve() {
    return solve_impl();
}

}  // namespace zebra_puzzle
