use std::cmp::Ordering;
use std::fmt;
use std::ops::{Add, Mul, Sub};

/// Type implementing arbitrary-precision decimal arithmetic
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Decimal {
    sign: bool,
    integer: Vec<u64>,
    fractional: Vec<u64>,
}

impl Decimal {
    pub fn try_from(input: &str) -> Option<Decimal> {
        let input = input.trim();
        if input.is_empty() {
            return None;
        }

        let mut s = input;
        let mut sign = true;
        if s.starts_with('-') {
            sign = false;
            s = &s[1..];
        } else if s.starts_with('+') {
            s = &s[1..];
        }

        if s.is_empty() {
            return None;
        }

        let parts: Vec<&str> = s.split('.').collect();
        if parts.len() > 2 {
            return None;
        }

        let integer_part_str = parts[0];
        let fractional_part_str = if parts.len() > 1 { parts[1] } else { "" };

        if integer_part_str.is_empty() && fractional_part_str.is_empty() {
            return None;
        }

        // Validate digits
        for c in integer_part_str.chars() {
            if !c.is_ascii_digit() {
                return None;
            }
        }
        for c in fractional_part_str.chars() {
            if !c.is_ascii_digit() {
                return None;
            }
        }

        // Parse integer part into a vector of digits (u64)
        let integer: Vec<u64> = integer_part_str
            .chars()
            .map(|c| c.to_digit(10).unwrap() as u64)
            .collect();

        // Parse fractional part into a vector of digits (u64)
        let fractional: Vec<u64> = fractional_part_str
            .chars()
            .map(|c| c.to_digit(10).unwrap() as u64)
            .collect();

        Some(Decimal {
            sign,
            integer,
            fractional,
        })
    }

    fn normalize(&self) -> Decimal {
        let mut d = self.clone();
        
        // Remove leading zeros from integer part
        while d.integer.len() > 1 && d.integer[0] == 0 {
            d.integer.remove(0);
        }
        
        // Remove trailing zeros from fractional part
        while d.fractional.len() > 1 && d.fractional.last().copied().unwrap_or(0) == 0 {
            d.fractional.pop();
        }
        
        // If integer part is empty or all zeros, ensure it has one zero
        if d.integer.is_empty() {
            d.integer.push(0);
        }
        
        // If fractional part is empty, ensure it has one zero? 
        // Actually, for comparison purposes, empty fractional is same as [0]
        // But let's keep it consistent. If fractional is empty, treat as [0]
        if d.fractional.is_empty() {
            d.fractional.push(0);
        }

        d
    }

    fn is_zero(&self) -> bool {
        self.integer == vec![0] && self.fractional == vec![0]
    }
}

impl fmt::Display for Decimal {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        if !self.sign {
            write!(f, "-")?;
        }
        write!(f, "{}", self.integer.iter().map(|d| d.to_string()).collect::<String>())?;
        if !self.fractional.is_empty() && !(self.fractional.len() == 1 && self.fractional[0] == 0) {
            write!(f, ".")?;
            write!(f, "{}", self.fractional.iter().map(|d| d.to_string()).collect::<String>())?;
        }
        Ok(())
    }
}

impl PartialOrd for Decimal {
    fn partial_cmp(&self, other: &Decimal) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

impl Ord for Decimal {
    fn cmp(&self, other: &Decimal) -> Ordering {
        if self.sign != other.sign {
            // Negative is less than positive
            if self.sign {
                Ordering::Greater
            } else {
                Ordering::Less
            }
        } else {
            let self_norm = self.normalize();
            let other_norm = other.normalize();
            
            // Compare integer parts
            let int_cmp = self_norm.integer.cmp(&other_norm.integer);
            if int_cmp != Ordering::Equal {
                return int_cmp;
            }
            
            // Compare fractional parts
            self_norm.fractional.cmp(&other_norm.fractional)
        }
    }
}

impl Add for Decimal {
    type Output = Decimal;

    fn add(self, other: Decimal) -> Decimal {
        let self_norm = self.normalize();
        let other_norm = other.normalize();

        if self_norm.sign != other_norm.sign {
            // Subtraction case
            if self_norm.is_zero() {
                return other_norm;
            }
            if other_norm.is_zero() {
                return self_norm;
            }
            
            // Determine which is larger to avoid negative intermediate results
            if self_norm.cmp(&other_norm) == Ordering::Greater {
                let res = sub_digits(&self_norm.integer, &self_norm.fractional, &other_norm.integer, &other_norm.fractional);
                Decimal {
                    sign: self_norm.sign,
                    integer: res.integer,
                    fractional: res.fractional,
                }
            } else {
                let res = sub_digits(&other_norm.integer, &other_norm.fractional, &self_norm.integer, &self_norm.fractional);
                Decimal {
                    sign: other_norm.sign,
                    integer: res.integer,
                    fractional: res.fractional,
                }
            }
        } else {
            // Addition case
            let res = add_digits(&self_norm.integer, &self_norm.fractional, &other_norm.integer, &other_norm.fractional);
            Decimal {
                sign: self_norm.sign,
                integer: res.integer,
                fractional: res.fractional,
            }
        }
    }
}

impl Sub for Decimal {
    type Output = Decimal;

    fn sub(self, other: Decimal) -> Decimal {
        // a - b = a + (-b)
        let mut neg_other = other;
        neg_other.sign = !neg_other.sign;
        self.add(neg_other)
    }
}

impl Mul for Decimal {
    type Output = Decimal;

    fn mul(self, other: Decimal) -> Decimal {
        let self_norm = self.normalize();
        let other_norm = other.normalize();

        if self_norm.is_zero() || other_norm.is_zero() {
            return Decimal {
                sign: true,
                integer: vec![0],
                fractional: vec![0],
            };
        }

        let sign = self_norm.sign != other_norm.sign;

        // Convert both to a single large integer (string) and multiply, then place decimal point.
        
        let digits_a: Vec<u32> = self_norm.integer.iter().chain(self_norm.fractional.iter()).map(|d| *d as u32).collect();
        let digits_b: Vec<u32> = other_norm.integer.iter().chain(other_norm.fractional.iter()).map(|d| *d as u32).collect();
        
        let len_frac_a = self_norm.fractional.len();
        let len_frac_b = other_norm.fractional.len();
        let total_frac_len = len_frac_a + len_frac_b;
        
        let prod = multiply_bigints(&digits_a, &digits_b);
        
        // Place decimal point
        // The product represents an integer. We need to insert decimal point from right.
        // If prod has fewer digits than total_frac_len, pad with leading zeros.
        
        let mut res_digits = prod;
        if res_digits.len() < total_frac_len {
            let zeros_needed = total_frac_len - res_digits.len();
            for _ in 0..zeros_needed {
                res_digits.insert(0, 0);
            }
        }
        
        let split_idx = res_digits.len() - total_frac_len;
        
        let res_integer: Vec<u64> = res_digits[..split_idx].iter().map(|d| *d as u64).collect();
        let res_fractional: Vec<u64> = res_digits[split_idx..].iter().map(|d| *d as u64).collect();
        
        // Normalize
        let mut res = Decimal {
            sign,
            integer: res_integer,
            fractional: res_fractional,
        };
        res = res.normalize();
        
        res
    }
}

fn add_digits(int_a: &[u64], frac_a: &[u64], int_b: &[u64], frac_b: &[u64]) -> Decimal {
    let len_frac_a = frac_a.len();
    let len_frac_b = frac_b.len();
    let max_len_frac = len_frac_a.max(len_frac_b);
    
    // Pad fractional parts
    let mut padded_frac_a = frac_a.to_vec();
    let mut padded_frac_b = frac_b.to_vec();
    
    if padded_frac_a.len() < max_len_frac {
        padded_frac_a.extend(std::iter::repeat(0).take(max_len_frac - padded_frac_a.len()));
    }
    if padded_frac_b.len() < max_len_frac {
        padded_frac_b.extend(std::iter::repeat(0).take(max_len_frac - padded_frac_b.len()));
    }
    
    // Add fractional parts
    let mut carry = 0u64;
    let mut res_frac = Vec::with_capacity(max_len_frac);
    for i in (0..max_len_frac).rev() {
        let sum = padded_frac_a[i] + padded_frac_b[i] + carry;
        res_frac.push(sum % 10);
        carry = sum / 10;
    }
    res_frac.reverse();
    
    // Add integer parts
    let len_int_a = int_a.len();
    let len_int_b = int_b.len();
    let max_len_int = len_int_a.max(len_int_b);
    
    let mut padded_int_a = int_a.to_vec();
    let mut padded_int_b = int_b.to_vec();
    
    if padded_int_a.len() < max_len_int {
        padded_int_a.insert(0, 0);
    }
    if padded_int_b.len() < max_len_int {
        padded_int_b.insert(0, 0);
    }
    
    let mut res_int = Vec::with_capacity(max_len_int + 1);
    let mut carry_int = carry;
    for i in (0..=max_len_int).rev() {
        let sum = padded_int_a[i] + padded_int_b[i] + carry_int;
        res_int.push(sum % 10);
        carry_int = sum / 10;
    }
    if carry_int > 0 {
        res_int.insert(0, carry_int);
    }
    
    // Remove leading zeros from integer part
    while res_int.len() > 1 && res_int[0] == 0 {
        res_int.remove(0);
    }
    
    // Remove trailing zeros from fractional part
    while res_frac.len() > 1 && res_frac.last().copied().unwrap_or(0) == 0 {
        res_frac.pop();
    }
    
    Decimal {
        sign: true,
        integer: res_int,
        fractional: res_frac,
    }
}

fn sub_digits(int_a: &[u64], frac_a: &[u64], int_b: &[u64], frac_b: &[u64]) -> Decimal {
    // Result is A - B where A >= B
    // Align fractional parts
    let len_frac_a = frac_a.len();
    let len_frac_b = frac_b.len();
    let max_len_frac = len_frac_a.max(len_frac_b);
    
    let mut padded_frac_a = frac_a.to_vec();
    let mut padded_frac_b = frac_b.to_vec();
    
    if padded_frac_a.len() < max_len_frac {
        padded_frac_a.extend(std::iter::repeat(0).take(max_len_frac - padded_frac_a.len()));
    }
    if padded_frac_b.len() < max_len_frac {
        padded_frac_b.extend(std::iter::repeat(0).take(max_len_frac - padded_frac_b.len()));
    }
    
    // Subtract fractional parts
    let mut borrow = 0u64;
    let mut res_frac = Vec::with_capacity(max_len_frac);
    for i in (0..max_len_frac).rev() {
        let diff = padded_frac_a[i] as i64 - padded_frac_b[i] as i64 - borrow as i64;
        if diff < 0 {
            res_frac.push((10 + diff) as u64);
            borrow = 1;
        } else {
            res_frac.push(diff as u64);
            borrow = 0;
        }
    }
    res_frac.reverse();
    
    // Subtract integer parts
    let len_int_a = int_a.len();
    let len_int_b = int_b.len();
    let max_len_int = len_int_a.max(len_int_b);
    
    let mut padded_int_a = int_a.to_vec();
    let mut padded_int_b = int_b.to_vec();
    
    if padded_int_a.len() < max_len_int {
        padded_int_a.insert(0, 0);
    }
    if padded_int_b.len() < max_len_int {
        padded_int_b.insert(0, 0);
    }
    
    let mut res_int = Vec::with_capacity(max_len_int);
    let mut borrow_int = borrow;
    for i in (0..=max_len_int).rev() {
        let diff = padded_int_a[i] as i64 - padded_int_b[i] as i64 - borrow_int as i64;
        if diff < 0 {
            res_int.push((10 + diff) as u64);
            borrow_int = 1;
        } else {
            res_int.push(diff as u64);
            borrow_int = 0;
        }
    }
    
    // Remove leading zeros
    while res_int.len() > 1 && res_int[0] == 0 {
        res_int.remove(0);
    }
    
    // Remove trailing zeros
    while res_frac.len() > 1 && res_frac.last().copied().unwrap_or(0) == 0 {
        res_frac.pop();
    }
    
    Decimal {
        sign: true,
        integer: res_int,
        fractional: res_frac,
    }
}

fn multiply_bigints(a: &[u32], b: &[u32]) -> Vec<u32> {
    if a.is_empty() || b.is_empty() {
        return vec![0];
    }
    
    let mut res = vec![0; a.len() + b.len()];
    
    for i in (0..a.len()).rev() {
        for j in (0..b.len()).rev() {
            let mul = (a[i] as u64) * (b[j] as u64) + res[i + j + 1] as u64;
            res[i + j] += (mul / 10) as u32;
            res[i + j + 1] = (mul % 10) as u32;
        }
    }
    
    // Remove leading zeros
    while res.len() > 1 && res[0] == 0 {
        res.remove(0);
    }
    
    res
}
