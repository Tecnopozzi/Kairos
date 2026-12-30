//
// This is only a SKELETON file for the 'Rational Numbers' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class Rational {
  constructor(numerator, denominator = 1) {
    if (denominator === 0) {
      throw new Error('Denominator cannot be zero');
    }

    const gcdValue = gcd(Math.abs(numerator), Math.abs(denominator));
    let reducedNum = numerator / gcdValue;
    let reducedDen = denominator / gcdValue;

    // Ensure standard form: denominator is always positive
    if (reducedDen < 0) {
      reducedNum = -reducedNum;
      reducedDen = -reducedDen;
    }

    this.numerator = reducedNum;
    this.denominator = reducedDen;
  }

  add(other) {
    const newNumerator = this.numerator * other.denominator + other.numerator * this.denominator;
    const newDenominator = this.denominator * other.denominator;
    return new Rational(newNumerator, newDenominator);
  }

  sub(other) {
    const newNumerator = this.numerator * other.denominator - other.numerator * this.denominator;
    const newDenominator = this.denominator * other.denominator;
    return new Rational(newNumerator, newDenominator);
  }

  mul(other) {
    const newNumerator = this.numerator * other.numerator;
    const newDenominator = this.denominator * other.denominator;
    return new Rational(newNumerator, newDenominator);
  }

  div(other) {
    const newNumerator = this.numerator * other.denominator;
    const newDenominator = this.denominator * other.numerator;
    return new Rational(newNumerator, newDenominator);
  }

  abs() {
    return new Rational(Math.abs(this.numerator), Math.abs(this.denominator));
  }

  exprational(n) {
    if (n >= 0) {
      return new Rational(
        Math.pow(this.numerator, n),
        Math.pow(this.denominator, n)
      );
    } else {
      const m = Math.abs(n);
      return new Rational(
        Math.pow(this.denominator, m),
        Math.pow(this.numerator, m)
      );
    }
  }

  expreal(base) {
    return Math.pow(base, this.numerator / this.denominator);
  }

  reduce() {
    return this;
  }
}

function gcd(a, b) {
  if (!b) return a;
  return gcd(b, a % b);
}
