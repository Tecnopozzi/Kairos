#if !defined(CRYPTO_SQUARE_H)
#define CRYPTO_SQUARE_H

#include <string>

namespace crypto_square {

class cipher {
public:
    explicit cipher(std::string const& text);
    std::string normalized_cipher_text() const;

private:
    std::string normalized_text_;
    size_t c_;
    size_t r_;
};

}  // namespace crypto_square

#endif // CRYPTO_SQUARE_H
