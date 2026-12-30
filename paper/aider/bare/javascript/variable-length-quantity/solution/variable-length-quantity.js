//
// This is only a SKELETON file for the 'Variable Length Quantity' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export const encode = (numbers) => {
  return numbers.flatMap(number => {
    const bytes = [];
    let n = number;
    
    // Extract 7-bit chunks
    if (n === 0) {
      bytes.push(0);
    } else {
      while (n > 0) {
        bytes.push(n & 0x7F);
        n >>= 7;
      }
    }
    
    // Reverse to get most significant byte first
    bytes.reverse();
    
    // Set continuation bit (bit 7) on all bytes except the last one
    for (let i = 0; i < bytes.length - 1; i++) {
      bytes[i] |= 0x80;
    }
    
    return bytes;
  });
};

export const decode = (bytes) => {
  const numbers = [];
  let currentNumber = 0;
  let inSequence = false;
  
  for (const byte of bytes) {
    inSequence = true;
    // Use unsigned right shift to ensure we treat the number as unsigned 32-bit
    // However, since we are building up the number, we need to be careful with shifts.
    // JavaScript bitwise operators work on 32-bit signed integers.
    // To handle 32-bit unsigned values correctly (up to 0xFFFFFFFF), we should use arithmetic
    // or mask appropriately.
    
    // Shift left by 7 bits. Since JS bitwise ops are 32-bit signed, shifting a large number
    // might cause issues if we don't handle it carefully. But since we are accumulating,
    // let's just use standard arithmetic for building the number to avoid sign extension issues
    // during intermediate steps, then mask at the end if necessary, or just rely on the fact
    // that the final result fits in 32-bit unsigned.
    
    // Actually, simpler approach: accumulate using standard arithmetic.
    currentNumber = (currentNumber << 7) + (byte & 0x7F);
    
    // If the high bit (bit 7) is 0, this is the last byte of the sequence
    if ((byte & 0x80) === 0) {
      // Mask to 32-bit unsigned to ensure correct representation if it exceeds 2^31-1
      numbers.push(currentNumber >>> 0);
      currentNumber = 0;
      inSequence = false;
    }
  }
  
  // If we ended while still in a sequence, it's an incomplete VLQ
  if (inSequence) {
    throw new Error('Incomplete sequence');
  }
  
  return numbers;
};
