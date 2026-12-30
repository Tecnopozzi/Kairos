#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    IncompleteNumber,
}

/// Convert a list of numbers to a stream of bytes encoded with variable length encoding.
pub fn to_bytes(values: &[u32]) -> Vec<u8> {
    let mut bytes = Vec::new();
    for &value in values {
        if value == 0 {
            bytes.push(0);
            continue;
        }

        let mut temp = value;
        let mut stack = Vec::new();
        while temp > 0 {
            stack.push((temp & 0x7F) as u8);
            temp >>= 7;
        }

        // stack now contains chunks from LSB to MSB.
        // VLQ requires MSB to LSB order.
        // The last byte in the VLQ sequence (the LSB chunk) should NOT have the high bit set.
        // All preceding bytes (MSB down to second-LSB) SHOULD have the high bit set.
        
        for i in (0..stack.len()).rev() {
            if i == 0 {
                // This is the LSB chunk (last in VLQ sequence)
                bytes.push(stack[i]);
            } else {
                // This is a higher-order chunk
                bytes.push(stack[i] | 0x80);
            }
        }
    }
    bytes
}

/// Given a stream of bytes, extract all numbers which are encoded in there.
pub fn from_bytes(bytes: &[u8]) -> Result<Vec<u32>, Error> {
    let mut numbers = Vec::new();
    let mut current_number: u32 = 0;
    let mut incomplete = false;

    for &byte in bytes {
        incomplete = true;
        current_number = (current_number << 7) | (byte & 0x7F) as u32;
        
        if byte & 0x80 == 0 {
            numbers.push(current_number);
            current_number = 0;
            incomplete = false;
        }
    }

    if incomplete {
        return Err(Error::IncompleteNumber);
    }

    Ok(numbers)
}
