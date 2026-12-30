#include "grade_school.h"
#include <algorithm>
#include <utility>

namespace grade_school {

void school::add(const std::string& name, int grade) {
    // Check if student already exists in any grade
    for (const auto& pair : roster_) {
        for (const auto& student : pair.second) {
            if (student == name) {
                return; // Student already exists, do not add
            }
        }
    }
    
    roster_[grade].push_back(name);
    // Sort students within the grade alphabetically
    std::sort(roster_[grade].begin(), roster_[grade].end());
}

std::vector<std::string> school::roster() const {
    std::vector<std::string> result;
    // Iterate through grades in ascending order (map keys are sorted)
    for (const auto& pair : roster_) {
        // Students within each grade are already sorted
        for (const auto& student : pair.second) {
            result.push_back(student);
        }
    }
    return result;
}

std::vector<std::string> school::grade(int grade) const {
    std::vector<std::string> result;
    auto it = roster_.find(grade);
    if (it != roster_.end()) {
        result = it->second;
    }
    std::sort(result.begin(), result.end());
    return result;
}

}  // namespace grade_school
