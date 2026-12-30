//
// This is only a SKELETON file for the 'Scale Generator' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class Scale {
  constructor(tonic) {
    this.tonic = tonic;
    this.sharps = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
    this.flats = ['C', 'D♭', 'D', 'E♭', 'E', 'F', 'G♭', 'G', 'A♭', 'A', 'B♭', 'B'];

    // Determine if we use sharps or flats based on the tonic
    // Keys with sharps: C, G, D, A, E, B, F# (Major)
    //                   a, e, b, f#, c#, g#, d# (Minor)
    // Keys with flats: F, Bb, Eb, Ab, Db, Gb (Major)
    //                  d, g, c, f, bb, eb (Minor)
    
    const lowerTonic = tonic.toLowerCase();
    
    // Check if tonic is in sharp keys
    const sharpKeys = [
      'c', 'g', 'd', 'a', 'e', 'b', 'f#',
      'a', 'e', 'b', 'f#', 'c#', 'g#', 'd#'
    ];
    
    if (sharpKeys.includes(lowerTonic)) {
      this.useSharps = true;
    } else {
      this.useSharps = false;
    }
  }

  chromatic() {
    const scale = this.useSharps ? this.sharps : this.flats;
    
    // Normalize the tonic to find its index in the scale
    // For sharps, we look for the note in the sharps array.
    // For flats, we look for the note in the flats array.
    // We need to handle case insensitivity and potential variations like 'bb' vs 'Bb'.
    
    let tonicIndex = -1;
    
    if (this.useSharps) {
      // Find index in sharps scale
      // The tonic might be 'c', 'C', 'c#', 'C#', etc.
      // We want to match the pitch class.
      // sharps array has 'C', 'C#', etc.
      // We can normalize the input tonic to match the format in the array.
      // If it's a sharp key, the tonic will likely be represented with # in the sharps array.
      // However, the input might be 'c' or 'C'.
      
      // Let's try to find the index by comparing normalized versions
      // Normalize input: if it ends with #, keep it. If not, just uppercase first letter?
      // Actually, simpler: iterate through the scale and compare pitch equivalence.
      // But since we have exact strings in the scale array, let's try to match.
      
      // If tonic is 'c', it matches 'C'.
      // If tonic is 'c#', it matches 'C#'.
      
      const normalizedTonic = this.tonic.charAt(0).toUpperCase() + this.tonic.slice(1);
      tonicIndex = scale.findIndex(note => note === normalizedTonic);
      
      // Fallback if exact match fails (e.g. 'C' vs 'c')
      if (tonicIndex === -1) {
         tonicIndex = scale.findIndex(note => note.toLowerCase() === this.tonic.toLowerCase());
      }
    } else {
      // For flats, the scale uses 'D♭', 'E♭', etc.
      // The input might be 'db', 'Db', 'd♭', etc.
      // We need to find the index in the flats array.
      
      // Normalize input to match flats array format if possible
      // Flats array: ['C', 'D♭', 'D', 'E♭', 'E', 'F', 'G♭', 'G', 'A♭', 'A', 'B♭', 'B']
      
      // Try to find by pitch equivalence
      // We can create a map of pitch to index for flats
      const pitchToIndex = {};
      scale.forEach((note, index) => {
        // Normalize note for comparison: replace ♭ with b, lowercase
        const normalizedNote = note.replace('♭', 'b').toLowerCase();
        pitchToIndex[normalizedNote] = index;
      });
      
      const normalizedInput = this.tonic.replace('♭', 'b').toLowerCase();
      tonicIndex = pitchToIndex[normalizedInput];
    }

    if (tonicIndex === -1) {
      throw new Error('Invalid tonic');
    }

    // Rotate the scale to start with the tonic
    const rotatedScale = [...scale.slice(tonicIndex), ...scale.slice(0, tonicIndex)];
    
    // Normalize the output:
    // "Return all notes in uppercase letters (except for the `b` for flats)"
    return rotatedScale.map(note => {
      if (this.useSharps) {
        return note; // Already in correct format like 'C#'
      } else {
        // Replace ♭ with b
        return note.replace('♭', 'b');
      }
    });
  }

  interval(intervals) {
    const chromaticScale = this.chromatic();
    const result = [chromaticScale[0]];
    let currentIndex = 0;
    
    for (const interval of intervals) {
      if (interval === 'm') {
        currentIndex += 1;
      } else if (interval === 'M') {
        currentIndex += 2;
      } else if (interval === 'A') {
        currentIndex += 3;
      } else {
        throw new Error('Invalid interval');
      }
      
      // Wrap around if necessary
      if (currentIndex >= 12) {
        currentIndex = currentIndex % 12;
      }
      
      result.push(chromaticScale[currentIndex]);
    }
    
    return result;
  }
}
