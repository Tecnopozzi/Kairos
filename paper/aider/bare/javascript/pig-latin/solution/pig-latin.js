//
// This is only a SKELETON file for the 'Pig Latin' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export const translate = (text) => {
  return text.split(' ').map(translateWord).join(' ');
};

const translateWord = (word) => {
  // Rule 1: If a word begins with a vowel sound, add "ay" to the end.
  // Vowel sounds are defined as starting with a, e, i, o, u, or the special cases "xr" or "yt".
  if (/^([aeiou]|xr|yt)/.test(word)) {
    return word + 'ay';
  }

  // Rule 3: If a word starts with zero or more consonants followed by "qu", 
  // move those consonants and the "qu" to the end.
  // We need to check for consonant clusters ending in "qu".
  const matchQu = word.match(/^([^aeiou]*qu)(.*)/);
  if (matchQu) {
    return matchQu[2] + matchQu[1] + 'ay';
  }

  // Rule 4: If a word starts with one or more consonants followed by "y", 
  // move the consonants preceding the "y" to the end.
  // Note: 'y' is treated as a vowel here if it's not the first letter.
  const matchY = word.match(/^([^aeiouy]+)(y.*)/);
  if (matchY) {
    return matchY[2] + matchY[1] + 'ay';
  }

  // Rule 2: If a word begins with one or more consonants, move them to the end.
  // This catches standard consonant clusters that don't end in 'qu' or 'y' in a vowel position.
  const matchConsonants = word.match(/^([^aeiou]+)(.*)/);
  if (matchConsonants) {
    return matchConsonants[2] + matchConsonants[1] + 'ay';
  }

  // Fallback (should not be reached if logic is correct)
  return word + 'ay';
};
