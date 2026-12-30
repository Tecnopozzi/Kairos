#include "phone_number.h"
#include <cctype>
#include <stdexcept>

namespace phone_number {

phone_number::phone_number(std::string const& phone_number) {
    std::string digits;
    for (char c : phone_number) {
        if (std::isdigit(static_cast<unsigned char>(c))) {
            digits += c;
        }
    }

    if (digits.length() == 11) {
        if (digits[0] == '1') {
            digits = digits.substr(1);
        } else {
            throw std::invalid_argument("Invalid phone number");
        }
    }

    if (digits.length() != 10) {
        throw std::invalid_argument("Invalid phone number");
    }

    // Check area code (first digit of the 10-digit number)
    // NXX NXX-XXXX where N is 2-9
    if (digits[0] < '2' || digits[0] > '9') {
        throw std::invalid_argument("Invalid phone number");
    }

    // Check exchange code (fourth digit of the 10-digit number)
    if (digits[3] < '2' || digits[3] > '9') {
        throw std::invalid_argument("Invalid phone number");
    }

    digits_ = digits;
}

std::string phone_number::number() const {
    return digits_;
}

}  // namespace phone_number
