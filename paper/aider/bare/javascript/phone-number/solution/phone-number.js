//
// This is only a SKELETON file for the 'Phone Number' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export const clean = (input) => {
  // Check for invalid characters (letters or invalid punctuation)
  if (/[a-zA-Z]/.test(input)) {
    throw new Error('Letters not permitted');
  }

  if (/[!@]/.test(input)) {
    throw new Error('Punctuations not permitted');
  }

  // Remove all non-digit characters
  let digits = input.replace(/\D/g, '');

  // Check length constraints
  if (digits.length < 10) {
    throw new Error('Incorrect number of digits');
  }
  if (digits.length > 11) {
    throw new Error('More than 11 digits');
  }

  // Handle country code
  if (digits.length === 11) {
    if (digits[0] !== '1') {
      throw new Error('11 digits must start with 1');
    }
    digits = digits.substring(1);
  }

  // Now digits should be 10 digits
  // Validate Area Code (first digit of the 10-digit number)
  // NXX NXX-XXXX where N is 2-9
  if (digits[0] === '0') {
    throw new Error('Area code cannot start with zero');
  }
  if (digits[0] === '1') {
    throw new Error('Area code cannot start with one');
  }

  // Validate Exchange Code (fourth digit of the 10-digit number)
  if (digits[3] === '0') {
    throw new Error('Exchange code cannot start with zero');
  }
  if (digits[3] === '1') {
    throw new Error('Exchange code cannot start with one');
  }

  return digits;
};
