//
// This is only a SKELETON file for the 'Palindrome Products' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class Palindromes {
  static generate({ minFactor, maxFactor }) {
    if (minFactor > maxFactor) {
      throw new Error('min must be <= max');
    }

    let smallest = null;
    let largest = null;

    // Find smallest palindrome
    // We iterate i from minFactor to maxFactor
    // We iterate j from i to maxFactor (to avoid duplicates and ensure i <= j)
    // We can stop early if i*i exceeds current smallest found
    for (let i = minFactor; i <= maxFactor; i++) {
      if (smallest !== null && i * i > smallest) {
        break;
      }
      for (let j = i; j <= maxFactor; j++) {
        const product = i * j;
        if (smallest !== null && product > smallest) {
          break;
        }
        if (this.isPalindrome(product)) {
          if (smallest === null || product < smallest) {
            smallest = product;
          }
        }
      }
    }

    // Find largest palindrome
    // We iterate i from maxFactor down to minFactor
    // We iterate j from i down to minFactor
    // We can stop early if i*i is less than current largest found
    for (let i = maxFactor; i >= minFactor; i--) {
      if (largest !== null && i * i < largest) {
        break;
      }
      for (let j = i; j >= minFactor; j--) {
        const product = i * j;
        if (largest !== null && product < largest) {
          break;
        }
        if (this.isPalindrome(product)) {
          if (largest === null || product > largest) {
            largest = product;
          }
        }
      }
    }

    if (smallest === null) {
      return {
        smallest: { value: null, factors: [] },
        largest: { value: null, factors: [] },
      };
    }

    const smallestFactors = this.findFactors(smallest, minFactor, maxFactor);
    const largestFactors = this.findFactors(largest, minFactor, maxFactor);

    return {
      smallest: { value: smallest, factors: smallestFactors },
      largest: { value: largest, factors: largestFactors },
    };
  }

  static isPalindrome(n) {
    const s = n.toString();
    const len = s.length;
    for (let i = 0; i < len / 2; i++) {
      if (s[i] !== s[len - 1 - i]) {
        return false;
      }
    }
    return true;
  }

  static findFactors(product, min, max) {
    const factors = [];
    for (let i = min; i <= Math.sqrt(product); i++) {
      if (product % i === 0) {
        const j = product / i;
        if (j >= min && j <= max) {
          factors.push([i, j]);
        }
      }
    }
    return factors;
  }
}
