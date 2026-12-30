//
// This is only a SKELETON file for the 'Complex Numbers' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class ComplexNumber {
  constructor(real = 0, imag = 0) {
    this.real = real;
    this.imag = imag;
  }

  add(other) {
    return new ComplexNumber(
      this.real + other.real,
      this.imag + other.imag
    );
  }

  sub(other) {
    return new ComplexNumber(
      this.real - other.real,
      this.imag - other.imag
    );
  }

  div(other) {
    const { real: a, imag: b } = this;
    const { real: c, imag: d } = other;
    const denominator = c * c + d * d;
    return new ComplexNumber(
      (a * c + b * d) / denominator,
      (b * c - a * d) / denominator
    );
  }

  mul(other) {
    const { real: a, imag: b } = this;
    const { real: c, imag: d } = other;
    return new ComplexNumber(
      a * c - b * d,
      b * c + a * d
    );
  }

  get abs() {
    return Math.sqrt(this.real * this.real + this.imag * this.imag);
  }

  get conj() {
    return new ComplexNumber(this.real, -this.imag);
  }

  get exp() {
    const { real: a, imag: b } = this;
    const expA = Math.exp(a);
    return new ComplexNumber(
      expA * Math.cos(b),
      expA * Math.sin(b)
    );
  }
}
