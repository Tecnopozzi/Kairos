use anyhow::Error;

/// While using `&[&str]` to handle flags is convenient for exercise purposes,
/// and resembles the output of [`std::env::args`], in real-world projects it is
/// both more convenient and more idiomatic to contain runtime configuration in
/// a dedicated struct. Therefore, we suggest that you do so in this exercise.
///
/// [`std::env::args`]: https://doc.rust-lang.org/std/env/fn.args.html
#[derive(Debug)]
pub struct Flags {
    print_line_numbers: bool,
    only_file_names: bool,
    case_insensitive: bool,
    invert_match: bool,
    match_entire_line: bool,
}

impl Flags {
    pub fn new(flags: &[&str]) -> Self {
        let mut print_line_numbers = false;
        let mut only_file_names = false;
        let mut case_insensitive = false;
        let mut invert_match = false;
        let mut match_entire_line = false;

        for &flag in flags {
            match flag {
                "-n" => print_line_numbers = true,
                "-l" => only_file_names = true,
                "-i" => case_insensitive = true,
                "-v" => invert_match = true,
                "-x" => match_entire_line = true,
                _ => {}
            }
        }

        Self {
            print_line_numbers,
            only_file_names,
            case_insensitive,
            invert_match,
            match_entire_line,
        }
    }
}

pub fn grep(pattern: &str, flags: &Flags, files: &[&str]) -> Result<Vec<String>, Error> {
    let mut results = Vec::new();

    for file in files {
        let content = std::fs::read_to_string(file)?;
        let mut lines = content.lines();
        let mut line_number = 1;

        for line in &mut lines {
            let line_to_search = if flags.case_insensitive {
                line.to_lowercase()
            } else {
                line.to_string()
            };

            let pattern_to_search = if flags.case_insensitive {
                pattern.to_lowercase()
            } else {
                pattern.to_string()
            };

            let matches = if flags.match_entire_line {
                line_to_search == pattern_to_search
            } else {
                line_to_search.contains(&pattern_to_search)
            };

            let final_match = if flags.invert_match {
                !matches
            } else {
                matches
            };

            if final_match {
                if flags.only_file_names {
                    results.push(file.to_string());
                    break;
                }

                let mut output = String::new();
                if files.len() > 1 {
                    output.push_str(file);
                    output.push(':');
                }
                if flags.print_line_numbers {
                    output.push_str(&line_number.to_string());
                    output.push(':');
                }
                output.push_str(line);
                results.push(output);
            }

            line_number += 1;
        }
    }

    Ok(results)
}
