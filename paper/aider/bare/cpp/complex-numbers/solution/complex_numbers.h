#if !defined(COMPLEX_NUMBERS_H)
#define COMPLEX_NUMBERS_H

#include <cmath>

namespace complex_numbers {

class Complex {
public:
    double real() const;
    double imag() const;
    
    Complex(double real = 0.0, double imag = 0.0);
    
    double abs() const;
    Complex conj() const;
    Complex operator+(const Complex& other) const;
    Complex operator-(const Complex& other) const;
    Complex operator*(const Complex& other) const;
    Complex operator/(const Complex& other) const;
    Complex exp() const;

    // Scalar operators
    Complex operator+(double scalar) const;
    Complex operator-(double scalar) const;
    Complex operator*(double scalar) const;
    Complex operator/(double scalar) const;

private:
    double re_;
    double im_;
};

// Scalar operators (lhs scalar, rhs Complex)
Complex operator+(double scalar, const Complex& other);
Complex operator-(double scalar, const Complex& other);
Complex operator*(double scalar, const Complex& other);
Complex operator/(double scalar, const Complex& other);

}  // namespace complex_numbers

#endif  // COMPLEX_NUMBERS_H
