#include "kindergarten_garden.h"
#include <algorithm>
#include <stdexcept>

namespace kindergarten_garden {

    namespace {
        const std::vector<std::string> students = {
            "Alice", "Bob", "Charlie", "David",
            "Eve", "Fred", "Ginny", "Harriet",
            "Ileana", "Joseph", "Kincaid", "Larry"
        };

        Plants char_to_plant(char c) {
            switch (c) {
                case 'G': return Plants::grass;
                case 'C': return Plants::clover;
                case 'R': return Plants::radishes;
                case 'V': return Plants::violets;
                default: return Plants::unknown;
            }
        }
    }

    std::array<Plants, 4> plants(std::string row1, std::string row2, std::string student) {
        auto it = std::find(students.begin(), students.end(), student);
        if (it == students.end()) {
            throw std::invalid_argument("Unknown student");
        }

        int index = std::distance(students.begin(), it);
        int start_col = index * 2;

        std::array<Plants, 4> result;
        result[0] = char_to_plant(row1[start_col]);
        result[1] = char_to_plant(row1[start_col + 1]);
        result[2] = char_to_plant(row2[start_col]);
        result[3] = char_to_plant(row2[start_col + 1]);

        return result;
    }

}  // namespace kindergarten_garden
