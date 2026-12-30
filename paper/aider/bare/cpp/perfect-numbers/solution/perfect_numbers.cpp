#include "perfect_numbers.h"
#include <stdexcept>

namespace perfect_numbers {

namespace {
    int aliquot_sum(int n) {
        int sum = 0;
        for (int i = 1; i <= n / 2; ++i) {
            if (n % i == 0) {
                sum += i;
            }
        }
        return sum;
    }
}

classification classify(int number) {
    if (number <= 0) {
        throw std::domain_error("Number must be positive");
    }
    
    int sum = aliquot_sum(number);
    if (sum == number) {
        return classification::perfect;
    } else if (sum > number) {
        return classification::abundant;
    } else {
        return classification::deficient;
    }
}

}  // namespace perfect_numbers
