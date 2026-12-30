//
// This is only a SKELETON file for the 'Say' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

const smallNumbers = [
  'zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine',
  'ten', 'eleven', 'twelve', 'thirteen', 'fourteen', 'fifteen', 'sixteen', 'seventeen', 'eighteen', 'nineteen'
];

const tens = [
  '', '', 'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety'
];

const scales = ['', 'thousand', 'million', 'billion'];

const saySmallNumber = (n) => {
  if (n < 20) {
    return smallNumbers[n];
  }
  if (n < 100) {
    const tenPart = tens[Math.floor(n / 10)];
    const onePart = n % 10;
    if (onePart === 0) {
      return tenPart;
    }
    return `${tenPart}-${smallNumbers[onePart]}`;
  }
  // n >= 100 and n < 1000
  const hundredPart = Math.floor(n / 100);
  const remainder = n % 100;
  let result = `${smallNumbers[hundredPart]} hundred`;
  if (remainder > 0) {
    result += ` ${saySmallNumber(remainder)}`;
  }
  return result;
};

export const say = (n) => {
  if (n < 0 || n > 999999999999) {
    throw new Error('Number must be between 0 and 999,999,999,999.');
  }

  if (n === 0) {
    return 'zero';
  }

  const chunks = [];
  let scaleIndex = 0;
  let tempN = n;

  while (tempN > 0) {
    const chunk = tempN % 1000;
    if (chunk > 0) {
      chunks.unshift({ value: chunk, scale: scales[scaleIndex] });
    }
    tempN = Math.floor(tempN / 1000);
    scaleIndex++;
  }

  return chunks.map((chunk) => {
    if (chunk.scale) {
      return `${saySmallNumber(chunk.value)} ${chunk.scale}`;
    }
    return saySmallNumber(chunk.value);
  }).join(' ');
};
