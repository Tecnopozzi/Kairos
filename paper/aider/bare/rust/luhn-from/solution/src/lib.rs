pub struct Luhn(String);

impl Luhn {
    pub fn is_valid(&self) -> bool {
        let mut sum = 0;
        let mut count = 0;

        for c in self.0.chars().rev() {
            if c.is_whitespace() {
                continue;
            }

            if !c.is_ascii_digit() {
                return false;
            }

            let mut digit = c.to_digit(10).unwrap();

            // Double every second digit from right to left
            if count % 2 == 1 {
                digit *= 2;
                if digit > 9 {
                    digit -= 9;
                }
            }

            sum += digit;
            count += 1;
        }

        count > 0 && sum % 10 == 0
    }
}

impl From<&str> for Luhn {
    fn from(input: &str) -> Self {
        Luhn(input.to_string())
    }
}

impl From<String> for Luhn {
    fn from(input: String) -> Self {
        Luhn(input)
    }
}

impl From<u8> for Luhn {
    fn from(input: u8) -> Self {
        Luhn(input.to_string())
    }
}

impl From<u16> for Luhn {
    fn from(input: u16) -> Self {
        Luhn(input.to_string())
    }
}

impl From<u32> for Luhn {
    fn from(input: u32) -> Self {
        Luhn(input.to_string())
    }
}

impl From<u64> for Luhn {
    fn from(input: u64) -> Self {
        Luhn(input.to_string())
    }
}

impl From<usize> for Luhn {
    fn from(input: usize) -> Self {
        Luhn(input.to_string())
    }
}
