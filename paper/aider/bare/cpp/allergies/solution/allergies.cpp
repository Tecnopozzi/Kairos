#include "allergies.h"
#include <vector>
#include <string>
#include <unordered_set>

namespace allergies {

namespace {
    struct allergen_entry {
        std::string name;
        unsigned value;
    };

    const std::vector<allergen_entry> allergens = {
        {"eggs", 1},
        {"peanuts", 2},
        {"shellfish", 4},
        {"strawberries", 8},
        {"tomatoes", 16},
        {"chocolate", 32},
        {"pollen", 64},
        {"cats", 128}
    };
}

allergy_test::allergy_test(unsigned score) : score_(score) {}

bool allergy_test::is_allergic_to(const std::string& allergen) const {
    for (const auto& entry : allergens) {
        if (entry.name == allergen) {
            return (score_ & entry.value) != 0;
        }
    }
    return false;
}

std::unordered_set<std::string> allergy_test::get_allergies() const {
    std::unordered_set<std::string> result;
    for (const auto& entry : allergens) {
        if ((score_ & entry.value) != 0) {
            result.insert(entry.name);
        }
    }
    return result;
}

}  // namespace allergies
