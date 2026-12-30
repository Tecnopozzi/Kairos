#[derive(Debug, PartialEq, Eq)]
pub struct Error;

#[derive(Debug, PartialEq)]
pub struct Scale {
    notes: Vec<String>,
}

impl Scale {
    pub fn new(tonic: &str, intervals: &str) -> Result<Scale, Error> {
        let chromatic = Scale::chromatic(tonic)?;
        let mut notes = vec![chromatic.notes[0].clone()];
        let mut index = 0;

        for interval in intervals.chars() {
            let steps = match interval {
                'm' => 1,
                'M' => 2,
                'A' => 3,
                _ => return Err(Error),
            };
            index += steps;
            if index >= chromatic.notes.len() {
                return Err(Error);
            }
            notes.push(chromatic.notes[index].clone());
        }

        Ok(Scale { notes })
    }

    pub fn chromatic(tonic: &str) -> Result<Scale, Error> {
        let chromatic_sharp = vec![
            "A", "A#", "B", "C", "C#", "D", "D#", "E", "F", "F#", "G", "G#",
        ];
        let chromatic_flat = vec![
            "A", "Bb", "B", "C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab",
        ];

        let notes = if Self::should_use_sharps(tonic) {
            chromatic_sharp
        } else {
            chromatic_flat
        };

        let tonic_index = notes.iter().position(|&n| n == tonic);
        match tonic_index {
            Some(idx) => {
                let mut scale_notes = Vec::new();
                for i in 0..12 {
                    scale_notes.push(notes[(idx + i) % 12].to_string());
                }
                // The chromatic scale should include the tonic again at the end (octave)
                scale_notes.push(notes[idx].to_string());
                Ok(Scale { notes: scale_notes })
            }
            None => Err(Error),
        }
    }

    pub fn enumerate(&self) -> Vec<String> {
        self.notes.clone()
    }

    fn should_use_sharps(tonic: &str) -> bool {
        // Based on instructions:
        // Use Sharps: G, D, A, E, B, F# major
        //             e, b, f#, c#, g#, d# minor
        // Use Flats:  F, Bb, Eb, Ab, Db, Gb major
        //             d, g, c, f, bb, eb minor
        // No Sharps or Flats: C major, a minor (treated as sharps usually in these exercises if forced, or neutral)
        
        let sharp_tonics = [
            "G", "D", "A", "E", "B", "F#",
            "e", "b", "f#", "c#", "g#", "d#",
        ];
        
        let flat_tonics = [
            "F", "Bb", "Eb", "Ab", "Db", "Gb",
            "d", "g", "c", "f", "bb", "eb",
        ];
        
        if sharp_tonics.contains(&tonic) {
            return true;
        }
        if flat_tonics.contains(&tonic) {
            return false;
        }
        
        // For C and a, default to sharps
        true
    }
}
