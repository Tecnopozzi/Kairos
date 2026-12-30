pub fn answer(command: &str) -> Option<i32> {
    if !command.starts_with("What is ") || !command.ends_with('?') {
        return None;
    }

    let mut parts = command
        .strip_prefix("What is ")
        .and_then(|s| s.strip_suffix('?'))
        .unwrap()
        .split_whitespace()
        .peekable();

    let mut result = match parts.next() {
        Some(n) => n.parse::<i32>().ok()?,
        None => return None,
    };

    while let Some(op) = parts.next() {
        match op {
            "plus" => {
                let val = parts.next()?.parse::<i32>().ok()?;
                result = result.checked_add(val)?;
            }
            "minus" => {
                let val = parts.next()?.parse::<i32>().ok()?;
                result = result.checked_sub(val)?;
            }
            "multiplied" => {
                if parts.next() != Some("by") {
                    return None;
                }
                let val = parts.next()?.parse::<i32>().ok()?;
                result = result.checked_mul(val)?;
            }
            "divided" => {
                if parts.next() != Some("by") {
                    return None;
                }
                let val = parts.next()?.parse::<i32>().ok()?;
                result = result.checked_div(val)?;
            }
            "raised" => {
                if parts.next() != Some("to") {
                    return None;
                }
                if parts.next() != Some("the") {
                    return None;
                }
                let val = parts.next()?.parse::<i32>().ok()?;
                result = result.checked_pow(val as u32)?;
            }
            _ => return None,
        }
    }

    if parts.next().is_some() {
        return None;
    }

    Some(result)
}
