#include "all_your_base.h"

namespace all_your_base {

std::vector<unsigned int> convert(unsigned int in_base, const std::vector<unsigned int>& digits, unsigned int out_base) {
    if (in_base < 2) {
        throw std::invalid_argument("Input base must be >= 2");
    }
    if (out_base < 2) {
        throw std::invalid_argument("Output base must be >= 2");
    }

    // Convert input digits to a single integer value
    // Using unsigned long long to prevent overflow for larger inputs
    unsigned long long value = 0;
    for (unsigned int digit : digits) {
        if (digit >= in_base) {
            throw std::invalid_argument("All digits must be >= 0 and < input base");
        }
        value = value * in_base + digit;
    }

    // Convert the integer value to the output base
    if (value == 0) {
        return {0};
    }

    std::vector<unsigned int> result;
    while (value > 0) {
        result.insert(result.begin(), static_cast<unsigned int>(value % out_base));
        value /= out_base;
    }

    return result;
}

}  // namespace all_your_base
