//
// This is only a SKELETON file for the 'Twelve Days' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export const recite = (startVerse, endVerse) => {
  const numbers = [
    'first',
    'second',
    'third',
    'fourth',
    'fifth',
    'sixth',
    'seventh',
    'eighth',
    'ninth',
    'tenth',
    'eleventh',
    'twelfth',
  ];

  const gifts = [
    'a Partridge in a Pear Tree',
    'two Turtle Doves',
    'three French Hens',
    'four Calling Birds',
    'five Gold Rings',
    'six Geese-a-Laying',
    'seven Swans-a-Swimming',
    'eight Maids-a-Milking',
    'nine Ladies Dancing',
    'ten Lords-a-Leaping',
    'eleven Pipers Piping',
    'twelve Drummers Drumming',
  ];

  const buildVerse = (verseNumber) => {
    let line = `On the ${numbers[verseNumber - 1]} day of Christmas my true love gave to me: `;
    
    const giftsList = [];
    for (let i = verseNumber; i >= 1; i--) {
      giftsList.push(gifts[i - 1]);
    }
    
    if (verseNumber > 1) {
      giftsList[0] = `and ${giftsList[0]}`;
    }
    
    return line + giftsList.join(', ') + '.';
  };

  if (endVerse === undefined) {
    return buildVerse(startVerse);
  }

  const verses = [];
  for (let i = startVerse; i <= endVerse; i++) {
    verses.push(buildVerse(i));
  }
  return verses;
};
