
# aider chat started at 2026-11-19 13:25:25

> Aider v0.86.3.dev+less  
> Model: openai/qwen3.6-35b-a3b with whole edit format  
> Git repo: none  
> Repo-map: disabled  
> Added lib.rs to the chat.  

#### # Description  
####   
#### Implement an arbitrary-precision `Decimal` class.  
####   
#### Floating point numbers are the most common representation of non-integer real numbers in computing, and they're a common standard defined by [IEEE 754](https://en.wikipedia.org/wiki/IEEE_754). They're very flexible and versatile, but they do have some limitations. Famously, in floating point arithmetic, [`0.1 + 0.2 != 0.3`](http://0.30000000000000004.com/).  
####   
#### The solution to this issue is to find another, lossless way to model arbitrary-precision non-integer reals. This may be less efficient in terms of memory or processing speed than floating point numbers; the goal is to provide exact results.  
####   
#### Despite `Decimal` being a custom type, we should still be able to treat them as numbers: the `==`, `<`, `>`, `+`, `-`, and `*` operators should all work as expected on Decimals. For expediency, you are not required to implement division, as arbitrary-precision division can very quickly get out of hand. (How do you represent arbitrary-precision `1/3`?)  
####   
#### In Rust, the way to get these operations on custom types is to implement the relevant traits for your custom object. In particular, you'll need to implement at least `PartialEq`, `PartialOrd`, `Add`, `Sub`, and `Mul`. Strictly speaking, given that the decimal numbers form a total ordering, you should also implement `Eq` and `Ord`, though those traits are not checked for by these tests.  
####   
#### # Note  
####   
#### It would be very easy to implement this exercise by using the [bigdecimal](https://crates.io/crates/bigdecimal) crate. Don't do that; implement this yourself.  
####   
#### ####  
####   
#### Use the above instructions to modify the supplied files: lib.rs  
#### Don't change the names of existing functions or classes, as they may be referenced from other code like unit tests, etc.  
#### Only use standard libraries, don't suggest installing any packages.  

lib.rs
```rust
use std::cmp::Ordering;
use std::ops::{Add, Mul, Sub};

/// Type implementing arbitrary-precision decimal arithmetic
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

        let mut chars = input.chars();
        let mut sign = true;
        
        if let Some(c) = chars.next() {
            if c == '-' {
                sign = false;
            } else if c != '+' {
                // If it's not a sign, it must be a digit or dot.
                // We need to handle the rest of the string.
                // Let's restart parsing logic to be cleaner.
            }
        }
        
        // Re-parse properly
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

impl Clone for Decimal {
    fn clone(&self) -> Self {
        Decimal {
            sign: self.sign,
            integer: self.integer.clone(),
            fractional: self.fractional.clone(),
        }
    }
}

impl PartialEq for Decimal {
    fn eq(&self, other: &Decimal) -> bool {
        if self.sign != other.sign {
            return false;
        }
        if self.is_zero() && other.is_zero() {
            return true;
        }
        
        let self_norm = self.normalize();
        let other_norm = other.normalize();
        
        self_norm.integer == other_norm.integer && self_norm.fractional == other_norm.fractional
    }
}

impl Eq for Decimal {}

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

        // Multiply integer parts and fractional parts as big integers
        // To make it easier, let's treat them as strings of digits and multiply
        
        // Convert to string representation for multiplication logic
        let int_a = self_norm.integer.iter().map(|d| *d as u32).collect::<Vec<u32>>();
        let frac_a = self_norm.fractional.iter().map(|d| *d as u32).collect::<Vec<u32>>();
        let int_b = other_norm.integer.iter().map(|d| *d as u32).collect::<Vec<u32>>();
        let frac_b = other_norm.fractional.iter().map(|d| *d as u32).collect::<Vec<u32>>();

        // Multiply A * B where A and B are effectively integers formed by concatenating int and frac
        // But we need to track decimal point position.
        
        // Let's multiply the two "integers" represented by the digits.
        // Value = (IntA * 10^len_fracA + FracA) * (IntB * 10^len_fracB + FracB)
        //       = IntA*IntB * 10^(lenA+lenB) + IntA*FracB * 10^lenB + FracA*IntB * 10^lenA + FracA*FracB
        
        // This is complex. Simpler approach:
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
    // Align fractional parts
    let max_frac_len = int_a.len().max(int_b.len()); // Not really used for frac alignment
    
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
        let diff = padded_frac_a[i] - padded_frac_b[i] - borrow;
        if diff < 0 {
            res_frac.push(10 + diff);
            borrow = 1;
        } else {
            res_frac.push(diff);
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
        let diff = padded_int_a[i] - padded_int_b[i] - borrow_int;
        if diff < 0 {
            res_int.push(10 + diff);
            borrow_int = 1;
        } else {
            res_int.push(diff);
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
```

> Tokens: 1.2k sent, 4.1k received.  
> Applied edit to lib.rs  
```
   Compiling decimal v0.1.0 (decimal)
warning: variable `sign` is assigned to, but never used
  --> src/lib.rs:19:13
   |
19 |         let mut sign = true;
   |             ^^^^^^^^
   |
   = note: consider using `_sign` instead
   = note: `#[warn(unused_variables)]` (part of `#[warn(unused)]`) on by default

warning: value assigned to `sign` is never read
  --> src/lib.rs:23:17
   |
23 |                 sign = false;
   |                 ^^^^^^^^^^^^
   |
   = help: maybe it is overwritten before being read?
   = note: `#[warn(unused_assignments)]` (part of `#[warn(unused)]`) on by default

warning: unused variable: `int_a`
   --> src/lib.rs:256:13
    |
256 |         let int_a = self_norm.integer.iter().map(|d| *d as u32).collect::<Vec<u32>>();
    |             ^^^^^ help: if this is intentional, prefix it with an underscore: `_int_a`

warning: unused variable: `frac_a`
   --> src/lib.rs:257:13
    |
257 |         let frac_a = self_norm.fractional.iter().map(|d| *d as u32).collect::<Vec<u32>>();
    |             ^^^^^^ help: if this is intentional, prefix it with an underscore: `_frac_a`

warning: unused variable: `int_b`
   --> src/lib.rs:258:13
    |
258 |         let int_b = other_norm.integer.iter().map(|d| *d as u32).collect::<Vec<u32>>();
    |             ^^^^^ help: if this is intentional, prefix it with an underscore: `_int_b`

warning: unused variable: `frac_b`
   --> src/lib.rs:259:13
    |
259 |         let frac_b = other_norm.fractional.iter().map(|d| *d as u32).collect::<Vec<u32>>();
    |             ^^^^^^ help: if this is intentional, prefix it with an underscore: `_frac_b`

warning: unused variable: `max_frac_len`
   --> src/lib.rs:311:9
    |
311 |     let max_frac_len = int_a.len().max(int_b.len()); // Not really used for frac alignment
    |         ^^^^^^^^^^^^ help: if this is intentional, prefix it with an underscore: `_max_frac_len`

warning: comparison is useless due to type limits
   --> src/lib.rs:403:12
    |
403 |         if diff < 0 {
    |            ^^^^^^^^
    |
    = note: `#[warn(unused_comparisons)]` on by default

warning: comparison is useless due to type limits
   --> src/lib.rs:432:12
    |
432 |         if diff < 0 {
    |            ^^^^^^^^

warning: `decimal` (lib test) generated 9 warnings (9 duplicates)
warning: `decimal` (lib) generated 9 warnings (run `cargo fix --lib -p decimal` to apply 5 suggestions)
error[E0277]: `Decimal` doesn't implement `Debug`
  --> tests/decimal.rs:53:5
   |
53 |     assert_eq!(decimal("0.1") + decimal("0.2"), decimal("0.3"));
   |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
  --> tests/decimal.rs:54:5
   |
54 |     assert_eq!(decimal(BIGS[0]) + decimal(BIGS[1]), decimal(BIGS[2]));
   |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
  --> tests/decimal.rs:55:5
   |
55 |     assert_eq!(decimal(BIGS[1]) + decimal(BIGS[0]), decimal(BIGS[2]));
   |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
  --> tests/decimal.rs:61:5
   |
61 |     assert_eq!(decimal(BIGS[2]) - decimal(BIGS[1]), decimal(BIGS[0]));
   |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
  --> tests/decimal.rs:62:5
   |
62 |     assert_eq!(decimal(BIGS[2]) - decimal(BIGS[0]), decimal(BIGS[1]));
   |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
  --> tests/decimal.rs:69:9
   |
69 |         assert_eq!(decimal(big) * decimal("2"), decimal(big) + decimal(big));
   |         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
  --> tests/decimal.rs:77:5
   |
77 |     assert_eq!(decimal("1.0") + decimal("0.0"), decimal("1.0"));
   |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
  --> tests/decimal.rs:78:5
   |
78 |     assert_eq!(decimal("0.1") + decimal("0.0"), decimal("0.1"));
   |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
  --> tests/decimal.rs:79:5
   |
79 |     assert_eq!(decimal("0.0") + decimal("1.0"), decimal("1.0"));
   |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
  --> tests/decimal.rs:80:5
   |
80 |     assert_eq!(decimal("0.0") + decimal("0.1"), decimal("0.1"));
   |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
  --> tests/decimal.rs:86:5
   |
86 |     assert_eq!(decimal("1.0") - decimal("0.0"), decimal("1.0"));
   |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
  --> tests/decimal.rs:87:5
   |
87 |     assert_eq!(decimal("0.1") - decimal("0.0"), decimal("0.1"));
   |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
  --> tests/decimal.rs:93:5
   |
93 |     assert_eq!(decimal("2.1") * decimal("1.0"), decimal("2.1"));
   |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
  --> tests/decimal.rs:94:5
   |
94 |     assert_eq!(decimal("1.0") * decimal("2.1"), decimal("2.1"));
   |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:126:5
    |
126 |     assert_eq!(decimal("0.1") + decimal("0.02"), decimal("0.12"));
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:139:5
    |
139 | /     assert_eq!(
140 | |         decimal("100000000000000000000000000000000000000000000")
141 | |             + decimal("0.00000000000000000000000000000000000000001"),
142 | |         decimal(BIGS[0])
143 | |     )
    | |_____^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:149:5
    |
149 | /     assert_eq!(
150 | |         decimal("10000000000000000000000000000000000000000000000.999999999999999999999999998",)
151 | |             + decimal(
152 | |                 "10000000000000000000000000000000000000000000000.000000000000000000000000002",
153 | |             ),
154 | |         decimal("20000000000000000000000000000000000000000000001")
155 | |     )
    | |_____^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:189:5
    |
189 |     assert_eq!(decimal("0") - decimal("1"), decimal("-1"));
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:190:5
    |
190 |     assert_eq!(decimal("5.5") + decimal("-6.5"), decimal("-1"));
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:196:5
    |
196 |     assert_eq!(decimal("+1"), decimal("1"));
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:197:5
    |
197 |     assert_eq!(decimal("+2.0") - decimal("-0002.0"), decimal("4"));
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:203:5
    |
203 |     assert_eq!(decimal("5") * decimal("-0.2"), decimal("-1"));
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:204:5
    |
204 |     assert_eq!(decimal("-20") * decimal("-0.2"), decimal("4"));
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:220:5
    |
220 |     assert_eq!(decimal("0.901") + decimal("0.1"), decimal("1.001"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:226:5
    |
226 |     assert_eq!(decimal("0.0901") + decimal("0.01"), decimal("0.1001"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:232:5
    |
232 |     assert_eq!(decimal("-1.99") + decimal("-0.01"), decimal("-2.0"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:238:5
    |
238 |     assert_eq!(decimal("-1.99") - decimal("0.01"), decimal("-2.0"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:244:5
    |
244 |     assert_eq!(decimal("-1.99") + decimal("-0.02"), decimal("-2.01"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:250:5
    |
250 |     assert_eq!(decimal("-1.99") - decimal("0.02"), decimal("-2.01"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:256:5
    |
256 |     assert_eq!(decimal("0.09") + decimal("0.01"), decimal("0.1"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:262:5
    |
262 |     assert_eq!(decimal("0.099") + decimal("0.001"), decimal("0.1"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:268:5
    |
268 |     assert_eq!(decimal("0.999") + decimal("0.001"), decimal("1.0"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:275:5
    |
275 |     assert_eq!(decimal("0.01") + decimal("-0.0001"), decimal("0.0099"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:281:5
    |
281 |     assert_eq!(decimal("0.01") - decimal("0.0001"), decimal("0.0099"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:287:5
    |
287 |     assert_eq!(decimal("1.0") + decimal("-0.01"), decimal("0.99"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:293:5
    |
293 |     assert_eq!(decimal("1.0") - decimal("0.01"), decimal("0.99"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:299:5
    |
299 |     assert_eq!(decimal("1.0") + decimal("-0.99"), decimal("0.01"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:305:5
    |
305 |     assert_eq!(decimal("1.0") - decimal("0.99"), decimal("0.01"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:311:5
    |
311 |     assert_eq!(decimal("-1.0") + decimal("0.01"), decimal("-0.99"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:317:5
    |
317 |     assert_eq!(decimal("0.011") + decimal("-0.001"), decimal("0.01"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:324:5
    |
324 |     assert_eq!(decimal("0.011") - decimal("0.001"), decimal("0.01"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:330:5
    |
330 |     assert_eq!(decimal("1.1") + decimal("-0.1"), decimal("1.0"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

error[E0277]: `Decimal` doesn't implement `Debug`
   --> tests/decimal.rs:336:5
    |
336 |     assert_eq!(decimal("1.1") - decimal("0.1"), decimal("1.0"))
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`

For more information about this error, try `rustc --explain E0277`.
error: could not compile `decimal` (test "decimal") due to 86 previous errors

```
####    Compiling decimal v0.1.0 (decimal)  
#### warning: variable `sign` is assigned to, but never used  
####   --> src/lib.rs:19:13  
####    |  
#### 19 |         let mut sign = true;  
####    |             ^^^^^^^^  
####    |  
####    = note: consider using `_sign` instead  
####    = note: `#[warn(unused_variables)]` (part of `#[warn(unused)]`) on by default  
####   
#### warning: value assigned to `sign` is never read  
####   --> src/lib.rs:23:17  
####    |  
#### 23 |                 sign = false;  
####    |                 ^^^^^^^^^^^^  
####    |  
####    = help: maybe it is overwritten before being read?  
####    = note: `#[warn(unused_assignments)]` (part of `#[warn(unused)]`) on by default  
####   
#### warning: unused variable: `int_a`  
####    --> src/lib.rs:256:13  
####     |  
#### 256 |         let int_a = self_norm.integer.iter().map(|d| *d as u32).collect::<Vec<u32>>();  
####     |             ^^^^^ help: if this is intentional, prefix it with an underscore: `_int_a`  
####   
#### warning: unused variable: `frac_a`  
####    --> src/lib.rs:257:13  
####     |  
#### 257 |         let frac_a = self_norm.fractional.iter().map(|d| *d as u32).collect::<Vec<u32>>();  
####     |             ^^^^^^ help: if this is intentional, prefix it with an underscore: `_frac_a`  
####   
#### warning: unused variable: `int_b`  
####    --> src/lib.rs:258:13  
####     |  
#### 258 |         let int_b = other_norm.integer.iter().map(|d| *d as u32).collect::<Vec<u32>>();  
####     |             ^^^^^ help: if this is intentional, prefix it with an underscore: `_int_b`  
####   
#### warning: unused variable: `frac_b`  
####    --> src/lib.rs:259:13  
####     |  
#### 259 |         let frac_b = other_norm.fractional.iter().map(|d| *d as u32).collect::<Vec<u32>>();  
####     |             ^^^^^^ help: if this is intentional, prefix it with an underscore: `_frac_b`  
####   
#### warning: unused variable: `max_frac_len`  
####    --> src/lib.rs:311:9  
####     |  
#### 311 |     let max_frac_len = int_a.len().max(int_b.len()); // Not really used for frac alignment  
####     |         ^^^^^^^^^^^^ help: if this is intentional, prefix it with an underscore: `_max_frac_len`  
####   
#### warning: comparison is useless due to type limits  
####    --> src/lib.rs:403:12  
####     |  
#### 403 |         if diff < 0 {  
####     |            ^^^^^^^^  
####     |  
####     = note: `#[warn(unused_comparisons)]` on by default  
####   
#### warning: comparison is useless due to type limits  
####    --> src/lib.rs:432:12  
####     |  
#### 432 |         if diff < 0 {  
####     |            ^^^^^^^^  
####   
#### warning: `decimal` (lib test) generated 9 warnings (9 duplicates)  
#### warning: `decimal` (lib) generated 9 warnings (run `cargo fix --lib -p decimal` to apply 5 suggestions)  
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####   --> tests/decimal.rs:53:5  
####    |  
#### 53 |     assert_eq!(decimal("0.1") + decimal("0.2"), decimal("0.3"));  
####    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####   --> tests/decimal.rs:54:5  
####    |  
#### 54 |     assert_eq!(decimal(BIGS[0]) + decimal(BIGS[1]), decimal(BIGS[2]));  
####    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####   --> tests/decimal.rs:55:5  
####    |  
#### 55 |     assert_eq!(decimal(BIGS[1]) + decimal(BIGS[0]), decimal(BIGS[2]));  
####    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####   --> tests/decimal.rs:61:5  
####    |  
#### 61 |     assert_eq!(decimal(BIGS[2]) - decimal(BIGS[1]), decimal(BIGS[0]));  
####    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####   --> tests/decimal.rs:62:5  
####    |  
#### 62 |     assert_eq!(decimal(BIGS[2]) - decimal(BIGS[0]), decimal(BIGS[1]));  
####    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####   --> tests/decimal.rs:69:9  
####    |  
#### 69 |         assert_eq!(decimal(big) * decimal("2"), decimal(big) + decimal(big));  
####    |         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####   --> tests/decimal.rs:77:5  
####    |  
#### 77 |     assert_eq!(decimal("1.0") + decimal("0.0"), decimal("1.0"));  
####    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####   --> tests/decimal.rs:78:5  
####    |  
#### 78 |     assert_eq!(decimal("0.1") + decimal("0.0"), decimal("0.1"));  
####    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####   --> tests/decimal.rs:79:5  
####    |  
#### 79 |     assert_eq!(decimal("0.0") + decimal("1.0"), decimal("1.0"));  
####    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####   --> tests/decimal.rs:80:5  
####    |  
#### 80 |     assert_eq!(decimal("0.0") + decimal("0.1"), decimal("0.1"));  
####    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####   --> tests/decimal.rs:86:5  
####    |  
#### 86 |     assert_eq!(decimal("1.0") - decimal("0.0"), decimal("1.0"));  
####    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####   --> tests/decimal.rs:87:5  
####    |  
#### 87 |     assert_eq!(decimal("0.1") - decimal("0.0"), decimal("0.1"));  
####    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####   --> tests/decimal.rs:93:5  
####    |  
#### 93 |     assert_eq!(decimal("2.1") * decimal("1.0"), decimal("2.1"));  
####    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####   --> tests/decimal.rs:94:5  
####    |  
#### 94 |     assert_eq!(decimal("1.0") * decimal("2.1"), decimal("2.1"));  
####    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:126:5  
####     |  
#### 126 |     assert_eq!(decimal("0.1") + decimal("0.02"), decimal("0.12"));  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:139:5  
####     |  
#### 139 | /     assert_eq!(  
#### 140 | |         decimal("100000000000000000000000000000000000000000000")  
#### 141 | |             + decimal("0.00000000000000000000000000000000000000001"),  
#### 142 | |         decimal(BIGS[0])  
#### 143 | |     )  
####     | |_____^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:149:5  
####     |  
#### 149 | /     assert_eq!(  
#### 150 | |         decimal("10000000000000000000000000000000000000000000000.999999999999999999999999998",)  
#### 151 | |             + decimal(  
#### 152 | |                 "10000000000000000000000000000000000000000000000.000000000000000000000000002",  
#### 153 | |             ),  
#### 154 | |         decimal("20000000000000000000000000000000000000000000001")  
#### 155 | |     )  
####     | |_____^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:189:5  
####     |  
#### 189 |     assert_eq!(decimal("0") - decimal("1"), decimal("-1"));  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:190:5  
####     |  
#### 190 |     assert_eq!(decimal("5.5") + decimal("-6.5"), decimal("-1"));  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:196:5  
####     |  
#### 196 |     assert_eq!(decimal("+1"), decimal("1"));  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:197:5  
####     |  
#### 197 |     assert_eq!(decimal("+2.0") - decimal("-0002.0"), decimal("4"));  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:203:5  
####     |  
#### 203 |     assert_eq!(decimal("5") * decimal("-0.2"), decimal("-1"));  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:204:5  
####     |  
#### 204 |     assert_eq!(decimal("-20") * decimal("-0.2"), decimal("4"));  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:220:5  
####     |  
#### 220 |     assert_eq!(decimal("0.901") + decimal("0.1"), decimal("1.001"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:226:5  
####     |  
#### 226 |     assert_eq!(decimal("0.0901") + decimal("0.01"), decimal("0.1001"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:232:5  
####     |  
#### 232 |     assert_eq!(decimal("-1.99") + decimal("-0.01"), decimal("-2.0"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:238:5  
####     |  
#### 238 |     assert_eq!(decimal("-1.99") - decimal("0.01"), decimal("-2.0"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:244:5  
####     |  
#### 244 |     assert_eq!(decimal("-1.99") + decimal("-0.02"), decimal("-2.01"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:250:5  
####     |  
#### 250 |     assert_eq!(decimal("-1.99") - decimal("0.02"), decimal("-2.01"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:256:5  
####     |  
#### 256 |     assert_eq!(decimal("0.09") + decimal("0.01"), decimal("0.1"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:262:5  
####     |  
#### 262 |     assert_eq!(decimal("0.099") + decimal("0.001"), decimal("0.1"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:268:5  
####     |  
#### 268 |     assert_eq!(decimal("0.999") + decimal("0.001"), decimal("1.0"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:275:5  
####     |  
#### 275 |     assert_eq!(decimal("0.01") + decimal("-0.0001"), decimal("0.0099"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:281:5  
####     |  
#### 281 |     assert_eq!(decimal("0.01") - decimal("0.0001"), decimal("0.0099"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:287:5  
####     |  
#### 287 |     assert_eq!(decimal("1.0") + decimal("-0.01"), decimal("0.99"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:293:5  
####     |  
#### 293 |     assert_eq!(decimal("1.0") - decimal("0.01"), decimal("0.99"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:299:5  
####     |  
#### 299 |     assert_eq!(decimal("1.0") + decimal("-0.99"), decimal("0.01"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:305:5  
####     |  
#### 305 |     assert_eq!(decimal("1.0") - decimal("0.99"), decimal("0.01"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:311:5  
####     |  
#### 311 |     assert_eq!(decimal("-1.0") + decimal("0.01"), decimal("-0.99"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:317:5  
####     |  
#### 317 |     assert_eq!(decimal("0.011") + decimal("-0.001"), decimal("0.01"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:324:5  
####     |  
#### 324 |     assert_eq!(decimal("0.011") - decimal("0.001"), decimal("0.01"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:330:5  
####     |  
#### 330 |     assert_eq!(decimal("1.1") + decimal("-0.1"), decimal("1.0"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### error[E0277]: `Decimal` doesn't implement `Debug`  
####    --> tests/decimal.rs:336:5  
####     |  
#### 336 |     assert_eq!(decimal("1.1") - decimal("0.1"), decimal("1.0"))  
####     |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ the trait `Debug` is not implemented for `Decimal`  
####   
#### For more information about this error, try `rustc --explain E0277`.  
#### error: could not compile `decimal` (test "decimal") due to 86 previous errors  
#### ####  
####   
#### See the testing errors above.  
#### The tests are correct, don't try and change them.  
#### Fix the code in lib.rs to resolve the errors.  

lib.rs
```rust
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
```

> Tokens: 14k sent, 3.7k received.  
> Applied edit to lib.rs  
```
   Compiling decimal v0.1.0 (decimal)
    Finished `test` profile [unoptimized + debuginfo] target(s) 
     Running unittests src/lib.rs (target/debug/build/decimal/a3aeb6fa8ed92ed6/out/decimal-a3aeb6fa8ed92ed6)

running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished 

     Running tests/decimal.rs (target/debug/build/decimal/15807ee51d3ad869/out/decimal-15807ee51d3ad869)

running 44 tests
test add ... FAILED
test add_away_decimal ... FAILED
test add_borrow ... FAILED
test add_borrow_integral ... FAILED
test add_borrow_integral_zeroes ... FAILED
test add_carry_over_negative ... FAILED
test add_carry_over_negative_with_fractional ... FAILED
test add_id ... FAILED
test add_into_fewer_digits ... FAILED
test add_uneven_position ... FAILED
test add_vary_precision ... FAILED
test borrow_from_negative ... FAILED
test carry_from_rightmost_into_integer ... FAILED
test carry_from_rightmost_more ... FAILED
test carry_from_rightmost_one ... FAILED
test carry_into_fractional_with_digits_to_right ... FAILED
test carry_into_integer ... FAILED
test cleanup_precision ... FAILED
test eq ... ok
test eq_vary_sig_digits ... FAILED
test explicit_positive ... FAILED
test gt ... ok
test gt_negative_and_zero ... ok
test gt_positive_and_negative ... ok
test gt_positive_and_zero ... ok
test gt_varying_negative_precisions ... FAILED
test gt_varying_positive_precisions ... ok
test lt ... ok
test mul ... FAILED
test mul_id ... FAILED
test ne ... ok
test multiply_by_negative ... FAILED
test negatives ... FAILED
test simple_partial_cmp ... ok
test sub ... FAILED
test sub_away_decimal ... FAILED
test sub_borrow ... FAILED
test sub_borrow_integral ... FAILED
test sub_borrow_integral_zeroes ... FAILED
test sub_carry_over_negative ... FAILED
test sub_carry_over_negative_with_fractional ... FAILED
test sub_id ... ok
test sub_into_fewer_digits ... FAILED
test unequal_number_of_decimal_places ... ok

failures:

---- add stdout ----

thread 'add' (10264) panicked at src/lib.rs:310:31:
index out of bounds: the len is 1 but the index is 1
note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace

---- add_away_decimal stdout ----

thread 'add_away_decimal' (10265) panicked at src/lib.rs:385:32:
index out of bounds: the len is 1 but the index is 1

---- add_borrow stdout ----

thread 'add_borrow' (10266) panicked at src/lib.rs:385:32:
index out of bounds: the len is 1 but the index is 1

---- add_borrow_integral stdout ----

thread 'add_borrow_integral' (10267) panicked at src/lib.rs:385:32:
index out of bounds: the len is 1 but the index is 1

---- add_borrow_integral_zeroes stdout ----

thread 'add_borrow_integral_zeroes' (10268) panicked at src/lib.rs:385:32:
index out of bounds: the len is 1 but the index is 1

---- add_carry_over_negative stdout ----

thread 'add_carry_over_negative' (10269) panicked at src/lib.rs:310:31:
index out of bounds: the len is 1 but the index is 1

---- add_carry_over_negative_with_fractional stdout ----

thread 'add_carry_over_negative_with_fractional' (10270) panicked at src/lib.rs:310:31:
index out of bounds: the len is 1 but the index is 1

---- add_id stdout ----

thread 'add_id' (10271) panicked at src/lib.rs:310:31:
index out of bounds: the len is 1 but the index is 1

---- add_into_fewer_digits stdout ----

thread 'add_into_fewer_digits' (10272) panicked at src/lib.rs:385:32:
index out of bounds: the len is 1 but the index is 1

---- add_uneven_position stdout ----

thread 'add_uneven_position' (10273) panicked at src/lib.rs:310:31:
index out of bounds: the len is 1 but the index is 1

---- add_vary_precision stdout ----

thread 'add_vary_precision' (10274) panicked at src/lib.rs:310:31:
index out of bounds: the len is 45 but the index is 45

---- borrow_from_negative stdout ----

thread 'borrow_from_negative' (10275) panicked at src/lib.rs:385:32:
index out of bounds: the len is 1 but the index is 1

---- carry_from_rightmost_into_integer stdout ----

thread 'carry_from_rightmost_into_integer' (10276) panicked at src/lib.rs:310:31:
index out of bounds: the len is 1 but the index is 1

---- carry_from_rightmost_more stdout ----

thread 'carry_from_rightmost_more' (10277) panicked at src/lib.rs:310:31:
index out of bounds: the len is 1 but the index is 1

---- carry_from_rightmost_one stdout ----

thread 'carry_from_rightmost_one' (10278) panicked at src/lib.rs:310:31:
index out of bounds: the len is 1 but the index is 1

---- carry_into_fractional_with_digits_to_right stdout ----

thread 'carry_into_fractional_with_digits_to_right' (10279) panicked at src/lib.rs:310:31:
index out of bounds: the len is 1 but the index is 1

---- carry_into_integer stdout ----

thread 'carry_into_integer' (10280) panicked at src/lib.rs:310:31:
index out of bounds: the len is 1 but the index is 1

---- cleanup_precision stdout ----

thread 'cleanup_precision' (10281) panicked at src/lib.rs:310:31:
index out of bounds: the len is 47 but the index is 47

---- eq_vary_sig_digits stdout ----

thread 'eq_vary_sig_digits' (10283) panicked at tests/decimal.rs:132:5:
assertion failed: decimal("0") == decimal("0000000000000.0000000000000000000000")

---- explicit_positive stdout ----

thread 'explicit_positive' (10284) panicked at src/lib.rs:310:31:
index out of bounds: the len is 1 but the index is 1

---- gt_varying_negative_precisions stdout ----

thread 'gt_varying_negative_precisions' (10289) panicked at tests/decimal.rs:178:5:
assertion failed: decimal("-0.01") > decimal("-0.1")

---- mul stdout ----

thread 'mul' (10292) panicked at src/lib.rs:310:31:
index out of bounds: the len is 45 but the index is 45

---- mul_id stdout ----

thread 'mul_id' (10293) panicked at tests/decimal.rs:93:5:
assertion `left == right` failed
  left: Decimal { sign: false, integer: [2], fractional: [1] }
 right: Decimal { sign: true, integer: [2], fractional: [1] }

---- multiply_by_negative stdout ----

thread 'multiply_by_negative' (10294) panicked at tests/decimal.rs:203:5:
assertion `left == right` failed
  left: Decimal { sign: true, integer: [1], fractional: [0] }
 right: Decimal { sign: false, integer: [1], fractional: [] }

---- negatives stdout ----

thread 'negatives' (10296) panicked at tests/decimal.rs:189:5:
assertion `left == right` failed
  left: Decimal { sign: false, integer: [1], fractional: [0] }
 right: Decimal { sign: false, integer: [1], fractional: [] }

---- sub stdout ----

thread 'sub' (10298) panicked at src/lib.rs:385:32:
index out of bounds: the len is 45 but the index is 45

---- sub_away_decimal stdout ----

thread 'sub_away_decimal' (10299) panicked at src/lib.rs:385:32:
index out of bounds: the len is 1 but the index is 1

---- sub_borrow stdout ----

thread 'sub_borrow' (10300) panicked at src/lib.rs:385:32:
index out of bounds: the len is 1 but the index is 1

---- sub_borrow_integral stdout ----

thread 'sub_borrow_integral' (10301) panicked at src/lib.rs:385:32:
index out of bounds: the len is 1 but the index is 1

---- sub_borrow_integral_zeroes stdout ----

thread 'sub_borrow_integral_zeroes' (10302) panicked at src/lib.rs:385:32:
index out of bounds: the len is 1 but the index is 1

---- sub_carry_over_negative stdout ----

thread 'sub_carry_over_negative' (10303) panicked at src/lib.rs:310:31:
index out of bounds: the len is 1 but the index is 1

---- sub_carry_over_negative_with_fractional stdout ----

thread 'sub_carry_over_negative_with_fractional' (10304) panicked at src/lib.rs:310:31:
index out of bounds: the len is 1 but the index is 1

---- sub_into_fewer_digits stdout ----

thread 'sub_into_fewer_digits' (10306) panicked at src/lib.rs:385:32:
index out of bounds: the len is 1 but the index is 1


failures:
    add
    add_away_decimal
    add_borrow
    add_borrow_integral
    add_borrow_integral_zeroes
    add_carry_over_negative
    add_carry_over_negative_with_fractional
    add_id
    add_into_fewer_digits
    add_uneven_position
    add_vary_precision
    borrow_from_negative
    carry_from_rightmost_into_integer
    carry_from_rightmost_more
    carry_from_rightmost_one
    carry_into_fractional_with_digits_to_right
    carry_into_integer
    cleanup_precision
    eq_vary_sig_digits
    explicit_positive
    gt_varying_negative_precisions
    mul
    mul_id
    multiply_by_negative
    negatives
    sub
    sub_away_decimal
    sub_borrow
    sub_borrow_integral
    sub_borrow_integral_zeroes
    sub_carry_over_negative
    sub_carry_over_negative_with_fractional
    sub_into_fewer_digits

test result: FAILED. 11 passed; 33 failed; 0 ignored; 0 measured; 0 filtered out; finished 

error: test failed, to rerun pass `--test decimal`

```