#include "complex_numbers.h"

namespace complex_numbers {

Complex::Complex(double real, double imag) : re_(real), im_(imag) {}

double Complex::real() const {
    return re_;
}

double Complex::imag() const {
    return im_;
}

double Complex::abs() const {
    return std::sqrt(re_ * re_ + im_ * im_);
}

Complex Complex::conj() const {
    return Complex(re_, -im_);
}

Complex Complex::operator+(const Complex& other) const {
    return Complex(re_ + other.re_, im_ + other.im_);
}

Complex Complex::operator-(const Complex& other) const {
    return Complex(re_ - other.re_, im_ - other.im_);
}

Complex Complex::operator*(const Complex& other) const {
    // (a + ib) * (c + id) = (ac - bd) + (ad + bc)i
    double real = re_ * other.re_ - im_ * other.im_;
    double imag = re_ * other.im_ + im_ * other.re_;
    return Complex(real, imag);
}

Complex Complex::operator/(const Complex& other) const {
    // (a + ib) / (c + id) = ((ac + bd) + (bc - ad)i) / (c^2 + d^2)
    double denominator = other.re_ * other.re_ + other.im_ * other.im_;
    double real = (re_ * other.re_ + im_ * other.im_) / denominator;
    double imag = (im_ * other.re_ - re_ * other.im_) / denominator;
    return Complex(real, imag);
}

Complex Complex::exp() const {
    // e^(a + ib) = e^a * (cos(b) + i*sin(b))
    double real = std::exp(re_) * std::cos(im_);
    double imag = std::exp(re_) * std::sin(im_);
    return Complex(real, imag);
}

Complex Complex::operator+(double scalar) const {
    return Complex(re_ + scalar, im_);
}

Complex Complex::operator-(double scalar) const {
    return Complex(re_ - scalar, im_);
}

Complex Complex::operator*(double scalar) const {
    return Complex(re_ * scalar, im_ * scalar);
}

Complex Complex::operator/(double scalar) const {
    return Complex(re_ / scalar, im_ / scalar);
}

// Scalar operators (lhs scalar, rhs Complex)
Complex operator+(double scalar, const Complex& other) {
    return Complex(scalar + other.re_, other.im_);
}

Complex operator-(double scalar, const Complex& other) {
    return Complex(scalar - other.re_, -other.im_);
}

Complex operator*(double scalar, const Complex& other) {
    return Complex(scalar * other.re_, scalar * other.im_);
}

Complex operator/(double scalar, const Complex& other) {
    double denominator = other.re_ * other.re_ + other.im_ * other.im_;
    double real = (scalar * other.re_) / denominator;
    double imag = (-scalar * other.im_) / denominator;
    return Complex(real, imag);
}

}  // namespace complex_numbers
