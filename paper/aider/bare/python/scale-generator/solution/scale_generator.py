class Scale:
    def __init__(self, tonic):
        self.tonic = tonic
        self.sharp_scale = ['A', 'A#', 'B', 'C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#']
        self.flat_scale = ['A', 'Bb', 'B', 'C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab']
        
        # Determine which scale to use based on the tonic
        # Keys with sharps:
        # Major: C, G, D, A, E, B, F#
        # Minor: a, e, b, f#, c#, g#, d#
        # Note: C and a are natural but follow sharps scale convention in this exercise
        
        sharp_tonics = {
            'C', 'G', 'D', 'A', 'E', 'B', 'F#',
            'a', 'e', 'b', 'f#', 'c#', 'g#', 'd#'
        }
        
        # Keys with flats:
        # Major: F, Bb, Eb, Ab, Db, Gb
        # Minor: d, g, c, f, bb, eb
        
        flat_tonics = {
            'F', 'Bb', 'Eb', 'Ab', 'Db', 'Gb',
            'd', 'g', 'c', 'f', 'bb', 'eb'
        }
        
        if tonic in sharp_tonics:
            self.scale = self.sharp_scale
        elif tonic in flat_tonics:
            self.scale = self.flat_scale
        else:
            # Default to flat if not found, though all standard keys should be covered
            self.scale = self.flat_scale

        # Normalize tonic to match the scale representation
        self.tonic_normalized = self._normalize_tonic(tonic)
        
        # Find the index of the tonic in the chosen scale
        self.start_index = self.scale.index(self.tonic_normalized)

    def _normalize_tonic(self, tonic):
        """Convert tonic to the correct representation (sharp or flat) for the chosen scale."""
        tonic_lower = tonic.lower()
        if tonic_lower == 'c':
            return 'C'
        elif tonic_lower == 'a':
            return 'A'
        elif tonic_lower == 'f':
            return 'F'
        elif tonic_lower == 'g':
            return 'G'
        elif tonic_lower == 'd':
            return 'D'
        elif tonic_lower == 'e':
            return 'E'
        elif tonic_lower == 'b':
            return 'B'
        elif tonic_lower == 'f#':
            return 'F#'
        elif tonic_lower == 'g#':
            return 'G#'
        elif tonic_lower == 'c#':
            return 'C#'
        elif tonic_lower == 'd#':
            return 'D#'
        elif tonic_lower == 'a#':
            return 'A#'
        elif tonic_lower == 'bb':
            return 'Bb'
        elif tonic_lower == 'eb':
            return 'Eb'
        elif tonic_lower == 'ab':
            return 'Ab'
        elif tonic_lower == 'db':
            return 'Db'
        elif tonic_lower == 'gb':
            return 'Gb'
        return tonic

    def chromatic(self):
        # Rotate the scale to start with the tonic
        rotated_scale = self.scale[self.start_index:] + self.scale[:self.start_index]
        return rotated_scale

    def interval(self, intervals):
        notes = [self.tonic_normalized]
        current_index = self.start_index
        
        for interval in intervals:
            if interval == 'm':
                current_index = (current_index + 1) % 12
            elif interval == 'M':
                current_index = (current_index + 2) % 12
            elif interval == 'A':
                current_index = (current_index + 3) % 12
            else:
                # Unknown interval, skip or handle error
                pass
            notes.append(self.scale[current_index])
            
        return notes
