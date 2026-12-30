#include "crypto_square.h"
#include <cctype>
#include <cmath>

namespace crypto_square {

cipher::cipher(std::string const& text) {
    std::string normalized;
    for (char c : text) {
        if (std::isalnum(static_cast<unsigned char>(c))) {
            normalized += std::tolower(static_cast<unsigned char>(c));
        }
    }

    normalized_text_ = normalized;

    if (normalized_text_.empty()) {
        c_ = 0;
        r_ = 0;
        return;
    }

    size_t len = normalized_text_.length();
    c_ = std::ceil(std::sqrt(len));
    r_ = std::ceil(static_cast<double>(len) / c_);
}

std::string cipher::normalized_cipher_text() const {
    if (normalized_text_.empty()) {
        return "";
    }

    std::string result;
    for (size_t i = 0; i < c_; ++i) {
        if (i > 0) {
            result += " ";
        }
        for (size_t j = 0; j < r_; ++j) {
            size_t idx = j * c_ + i;
            if (idx < normalized_text_.length()) {
                result += normalized_text_[idx];
            } else {
                result += " ";
            }
        }
    }

    return result;
}

}  // namespace crypto_square
