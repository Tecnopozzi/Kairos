//
// This is only a SKELETON file for the 'Bottle Song' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

const numberWords = [
  'No',
  'One',
  'Two',
  'Three',
  'Four',
  'Five',
  'Six',
  'Seven',
  'Eight',
  'Nine',
  'Ten',
];

const numberWordsLower = [
  'no',
  'one',
  'two',
  'three',
  'four',
  'five',
  'six',
  'seven',
  'eight',
  'nine',
  'ten',
];

export const recite = (initialBottlesCount, takeDownCount) => {
  let verses = [];
  for (let i = 0; i < takeDownCount; i++) {
    if (i > 0) {
      verses.push('');
    }
    
    const currentBottles = initialBottlesCount - i;
    const nextBottles = currentBottles - 1;

    const currentWord = numberWords[currentBottles];
    const nextWord = numberWordsLower[nextBottles];

    const currentBottleText = currentBottles === 1 ? 'bottle' : 'bottles';
    const nextBottleText = nextBottles === 1 ? 'bottle' : 'bottles';

    const verse = [
      `${currentWord} green ${currentBottleText} hanging on the wall,`,
      `${currentWord} green ${currentBottleText} hanging on the wall,`,
      `And if one green bottle should accidentally fall,`,
      `There'll be ${nextWord} green ${nextBottleText} hanging on the wall.`,
    ];

    verses.push(...verse);
  }

  return verses;
};
