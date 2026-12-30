#include "parallel_letter_frequency.h"
#include <algorithm>
#include <execution>
#include <map>
#include <vector>
#include <string>
#include <string_view>
#include <cctype>

namespace parallel_letter_frequency {

namespace {
    std::map<char, int> count_letters(std::string_view text) {
        std::map<char, int> counts;
        for (char c : text) {
            if (std::isalpha(static_cast<unsigned char>(c))) {
                counts[std::tolower(static_cast<unsigned char>(c))]++;
            }
        }
        return counts;
    }
    
    std::map<char, int> merge_maps(const std::map<char, int>& a, const std::map<char, int>& b) {
        std::map<char, int> result = a;
        for (const auto& pair : b) {
            result[pair.first] += pair.second;
        }
        return result;
    }
}

std::map<char, int> frequency(const std::vector<std::string_view>& texts) {
    if (texts.empty()) {
        return {};
    }

    // Use parallel transform_reduce to count frequencies
    // 1. Transform each string into a map of char counts
    // 2. Reduce all maps by merging them
    
    std::map<char, int> total_counts = std::transform_reduce(
        std::execution::par,
        texts.begin(),
        texts.end(),
        std::map<char, int>{}, // Initial value
        merge_maps             // Binary operation to merge maps
    );

    return total_counts;
}

}
