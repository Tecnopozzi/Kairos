// The code below is a stub. Just enough to satisfy the compiler.
// In order to pass the tests you can add-to or change any of this code.

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    InvalidRowCount(usize),
    InvalidColumnCount(usize),
}

pub fn convert(input: &str) -> Result<String, Error> {
    let rows: Vec<&str> = input.lines().collect();
    let row_count = rows.len();

    if row_count == 0 {
        return Ok(String::new());
    }

    if row_count % 4 != 0 {
        return Err(Error::InvalidRowCount(row_count));
    }

    let col_count = rows[0].len();
    if col_count == 0 {
        return Ok(String::new());
    }
    if col_count % 3 != 0 {
        return Err(Error::InvalidColumnCount(col_count));
    }

    for row in &rows {
        if row.len() != col_count {
            return Err(Error::InvalidColumnCount(row.len()));
        }
    }

    let num_rows = row_count / 4;
    let num_digits = col_count / 3;

    let mut result_lines = Vec::new();

    for r in 0..num_rows {
        let mut line_result = String::new();
        for c in 0..num_digits {
            let digit_str = format!(
                "{}{}{}",
                rows[r * 4].chars().skip(c * 3).take(3).collect::<String>(),
                rows[r * 4 + 1].chars().skip(c * 3).take(3).collect::<String>(),
                rows[r * 4 + 2].chars().skip(c * 3).take(3).collect::<String>()
            );
            let digit = match digit_str.as_str() {
                " _ ||||_|" => "0",
                "     |||  " => "1",
                " _  _||_| " => "2",
                " _  _| _|" => "3",
                "   |_|  |" => "4",
                " _ |_  _|" => "5",
                " _ |_ |_|" => "6",
                " _   |  |" => "7",
                " _ |_||_|" => "8",
                " _ |_| _|" => "9",
                _ => "?",
            };
            line_result.push_str(digit);
        }
        result_lines.push(line_result);
    }

    Ok(result_lines.join(","))
}
