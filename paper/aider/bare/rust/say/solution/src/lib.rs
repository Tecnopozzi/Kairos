pub fn encode(n: u64) -> String {
    if n == 0 {
        return "zero".to_string();
    }

    let mut parts = Vec::new();
    let mut current = n;
    let mut scale_index = 0;
    
    // Scales for chunks of 1000
    // 0: (empty), 1: thousand, 2: million, 3: billion, 4: trillion, 5: quadrillion, 6: quintillion
    let scales = [
        "",
        "thousand",
        "million",
        "billion",
        "trillion",
        "quadrillion",
        "quintillion",
    ];

    while current > 0 {
        let chunk = current % 1000;
        current /= 1000;
        
        if chunk != 0 {
            let mut chunk_str = encode_chunk(chunk);
            if scale_index < scales.len() && !scales[scale_index].is_empty() {
                chunk_str.push_str(" ");
                chunk_str.push_str(scales[scale_index]);
            }
            parts.push(chunk_str);
        }
        scale_index += 1;
    }

    parts.reverse();
    parts.join(" ")
}

fn encode_chunk(n: u64) -> String {
    // n is guaranteed to be between 1 and 999
    let mut result = String::new();
    
    let hundreds = n / 100;
    let remainder = n % 100;
    
    if hundreds > 0 {
        result.push_str(&encode_digit(hundreds));
        result.push_str(" hundred");
        if remainder > 0 {
            result.push_str(" ");
        }
    }
    
    if remainder > 0 {
        result.push_str(&encode_tens(remainder));
    }
    
    result
}

fn encode_digit(n: u64) -> String {
    match n {
        1 => "one".to_string(),
        2 => "two".to_string(),
        3 => "three".to_string(),
        4 => "four".to_string(),
        5 => "five".to_string(),
        6 => "six".to_string(),
        7 => "seven".to_string(),
        8 => "eight".to_string(),
        9 => "nine".to_string(),
        _ => panic!("Invalid digit"),
    }
}

fn encode_tens(n: u64) -> String {
    if n < 20 {
        match n {
            1 => "one".to_string(),
            2 => "two".to_string(),
            3 => "three".to_string(),
            4 => "four".to_string(),
            5 => "five".to_string(),
            6 => "six".to_string(),
            7 => "seven".to_string(),
            8 => "eight".to_string(),
            9 => "nine".to_string(),
            10 => "ten".to_string(),
            11 => "eleven".to_string(),
            12 => "twelve".to_string(),
            13 => "thirteen".to_string(),
            14 => "fourteen".to_string(),
            15 => "fifteen".to_string(),
            16 => "sixteen".to_string(),
            17 => "seventeen".to_string(),
            18 => "eighteen".to_string(),
            19 => "nineteen".to_string(),
            _ => panic!("Invalid number for teens"),
        }
    } else {
        let tens_digit = n / 10;
        let ones_digit = n % 10;
        
        let tens_str = match tens_digit {
            2 => "twenty",
            3 => "thirty",
            4 => "forty",
            5 => "fifty",
            6 => "sixty",
            7 => "seventy",
            8 => "eighty",
            9 => "ninety",
            _ => panic!("Invalid tens digit"),
        };
        
        if ones_digit > 0 {
            format!("{}-{}", tens_str, encode_digit(ones_digit))
        } else {
            tens_str.to_string()
        }
    }
}
