use std::collections::HashMap;

pub struct CodonsInfo<'a> {
    map: HashMap<&'a str, &'a str>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Error;

impl<'a> CodonsInfo<'a> {
    pub fn name_for(&self, codon: &str) -> Result<&'a str, Error> {
        if codon.len() != 3 {
            return Err(Error);
        }

        let mut candidates = Vec::new();
        for c1 in expand(codon.chars().next().unwrap_or('\0')) {
            for c2 in expand(codon.chars().nth(1).unwrap_or('\0')) {
                for c3 in expand(codon.chars().nth(2).unwrap_or('\0')) {
                    candidates.push(format!("{}{}{}", c1, c2, c3));
                }
            }
        }

        for candidate in candidates {
            if let Some(&name) = self.map.get(candidate.as_str()) {
                return Ok(name);
            }
        }

        Err(Error)
    }

    pub fn of_rna(&self, rna: &str) -> Result<Vec<&'a str>, Error> {
        let mut proteins = Vec::new();
        for chunk in rna.as_bytes().chunks(3) {
            let codon = std::str::from_utf8(chunk).map_err(|_| Error)?;
            if codon.len() != 3 {
                return Err(Error);
            }
            let protein = self.name_for(codon)?;
            if protein == "Stop" {
                break;
            }
            proteins.push(protein);
        }
        Ok(proteins)
    }
}

pub fn parse<'a>(pairs: Vec<(&'a str, &'a str)>) -> CodonsInfo<'a> {
    let mut map = HashMap::new();
    for (codon, name) in pairs {
        map.insert(codon, name);
    }
    CodonsInfo { map }
}

fn expand(c: char) -> Vec<char> {
    match c {
        'A' => vec!['A'],
        'C' => vec!['C'],
        'G' => vec!['G'],
        'T' => vec!['T'],
        'R' => vec!['A', 'G'],
        'Y' => vec!['C', 'T'],
        'S' => vec!['C', 'G'],
        'W' => vec!['A', 'T'],
        'K' => vec!['G', 'T'],
        'M' => vec!['A', 'C'],
        'B' => vec!['C', 'G', 'T'],
        'D' => vec!['A', 'G', 'T'],
        'H' => vec!['A', 'C', 'T'],
        'V' => vec!['A', 'C', 'G'],
        'N' => vec!['A', 'C', 'G', 'T'],
        _ => vec![c],
    }
}
