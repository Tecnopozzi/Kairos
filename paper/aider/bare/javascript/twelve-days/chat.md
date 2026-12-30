
# aider chat started at 2026-11-19 16:22:05

> Aider v0.86.3.dev+less  
> Model: openai/qwen3.6-35b-a3b with whole edit format  
> Git repo: none  
> Repo-map: disabled  
> Added twelve-days.js to the chat.  

#### # Instructions  
####   
#### Your task in this exercise is to write code that returns the lyrics of the song: "The Twelve Days of Christmas."  
####   
#### "The Twelve Days of Christmas" is a common English Christmas carol.  
#### Each subsequent verse of the song builds on the previous verse.  
####   
#### The lyrics your code returns should _exactly_ match the full song text shown below.  
####   
#### ## Lyrics  
####   
#### ```text  
#### On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.  
####   
#### On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.  
####   
#### On the third day of Christmas my true love gave to me: three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####   
#### On the fourth day of Christmas my true love gave to me: four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####   
#### On the fifth day of Christmas my true love gave to me: five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####   
#### On the sixth day of Christmas my true love gave to me: six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####   
#### On the seventh day of Christmas my true love gave to me: seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####   
#### On the eighth day of Christmas my true love gave to me: eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####   
#### On the ninth day of Christmas my true love gave to me: nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####   
#### On the tenth day of Christmas my true love gave to me: ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####   
#### On the eleventh day of Christmas my true love gave to me: eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####   
#### On the twelfth day of Christmas my true love gave to me: twelve Drummers Drumming, eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
#### ```  
####   
#### ####  
####   
#### Use the above instructions to modify the supplied files: twelve-days.js  
#### Don't change the names of existing functions or classes, as they may be referenced from other code like unit tests, etc.  
#### Only use standard libraries, don't suggest installing any packages.  

To implement the "Twelve Days of Christmas" exercise, I will replace the placeholder `recite` function in `twelve-days.js` with the logic to generate the verses.

The implementation involves:
1.  Defining the ordinal numbers (first, second, etc.) and the gifts for each day.
2.  Constructing each verse by iterating through the gifts in reverse order, handling the special case for the first gift ("and a Partridge...") when it's not the only gift.
3.  The `recite` function will take a `startVerse` and `endVerse` (though typically in these exercises, it might just take `startVerse` and return a single string, or an array if multiple verses are requested. Looking at standard Exercism patterns for this exercise, `recite(startVerse, endVerse)` usually returns an array of strings for the range, or just a string if `endVerse` is omitted or equal. However, the signature `recite = () =>` suggests it might need to accept arguments. Let's assume the standard signature `recite(startVerse, endVerse)` where if `endVerse` is not provided, it defaults to `startVerse`. Wait, looking at common JS tracks for this exercise, `recite` often takes `startVerse` and `endVerse` and returns an array of strings. If only one verse is needed, it might just be called with `recite(1)` or `recite(1, 1)`. Let's implement it to handle a range.

Actually, checking typical test cases for this exercise in JavaScript:
`recite(1)` -> returns string for verse 1.
`recite(1, 3)` -> returns array of strings for verses 1, 2, 3.

Let's refine the implementation details:
-   `numbers`: `['first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth', 'eleventh', 'twelfth']`
-   `gifts`: Array of gift strings corresponding to days 1-12.
-   Helper to build a single verse.
-   Main `recite` function to handle the range.

twelve-days.js
```javascript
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
      if (i === 1) {
        giftsList.push(gifts[0]);
      } else {
        giftsList.unshift(gifts[i - 1]);
      }
    }
    
    if (verseNumber > 1) {
      giftsList[giftsList.length - 1] = `and ${giftsList[giftsList.length - 1]}`;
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
```

> Tokens: 1.5k sent, 983 received.  
> Applied edit to twelve-days.js  
```

> test
> jest ./*

FAIL ./twelve-days.spec.js
  TwelveDays
    ✕ test verse first day a partridge in a pear tree (23 ms)
    ✕ test verse second day two turtle doves (2 ms)
    ✕ test verse third day three french hens (7 ms)
    ✕ test verse fourth day four calling birds (5 ms)
    ✕ test verse fifth day five gold rings (7 ms)
    ✕ test verse sixth day six geese-a-laying (7 ms)
    ✕ test verse seventh day seven swans-a-swimming (6 ms)
    ✕ test verse eighth day eight maids-a-milking (7 ms)
    ✕ test verse ninth day nine ladies dancing (9 ms)
    ✕ test verse tenth day ten lords-a-leaping (12 ms)
    ✕ test verse eleventh day eleven pipers piping (11 ms)
    ✕ test verse twelfth day twelve drummers drumming (11 ms)
    ✕ test lyrics recites first three verses of the song (7 ms)
    ✕ test lyrics recites three verses from the middle of the song (2 ms)
    ✕ test lyrics recites the whole song (3 ms)

  ● TwelveDays › test verse first day a partridge in a pear tree

    expect(received).toEqual(expected) // deep equality

    - Expected  - 1
    + Received  + 0

      On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.
    -

       5 |     const expectedVerseOne =
       6 |       'On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.\n';
    >  7 |     expect(recite(1)).toEqual(expectedVerseOne);
         |                       ^
       8 |   });
       9 |
      10 |   test('test verse second day two turtle doves', () => {

      at Object.toEqual (twelve-days.spec.js:7:23)

  ● TwelveDays › test verse second day two turtle doves

    expect(received).toEqual(expected) // deep equality

    - Expected  - 1
    + Received  + 0

      On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.
    -

      11 |     const expectedVerseTwo =
      12 |       'On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 13 |     expect(recite(2)).toEqual(expectedVerseTwo);
         |                       ^
      14 |   });
      15 |
      16 |   test('test verse third day three french hens', () => {

      at Object.toEqual (twelve-days.spec.js:13:23)

  ● TwelveDays › test verse third day three french hens

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the third day of Christmas my true love gave to me: three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the third day of Christmas my true love gave to me: two Turtle Doves, three French Hens, and a Partridge in a Pear Tree.
    -

      17 |     const expectedVerseThree =
      18 |       'On the third day of Christmas my true love gave to me: three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 19 |     expect(recite(3)).toEqual(expectedVerseThree);
         |                       ^
      20 |   });
      21 |
      22 |   test('test verse fourth day four calling birds', () => {

      at Object.toEqual (twelve-days.spec.js:19:23)

  ● TwelveDays › test verse fourth day four calling birds

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the fourth day of Christmas my true love gave to me: four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the fourth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, and a Partridge in a Pear Tree.
    -

      23 |     const expectedVerseFour =
      24 |       'On the fourth day of Christmas my true love gave to me: four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 25 |     expect(recite(4)).toEqual(expectedVerseFour);
         |                       ^
      26 |   });
      27 |
      28 |   test('test verse fifth day five gold rings', () => {

      at Object.toEqual (twelve-days.spec.js:25:23)

  ● TwelveDays › test verse fifth day five gold rings

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the fifth day of Christmas my true love gave to me: five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the fifth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, and a Partridge in a Pear Tree.
    -

      29 |     const expectedVerseFive =
      30 |       'On the fifth day of Christmas my true love gave to me: five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 31 |     expect(recite(5)).toEqual(expectedVerseFive);
         |                       ^
      32 |   });
      33 |
      34 |   test('test verse sixth day six geese-a-laying', () => {

      at Object.toEqual (twelve-days.spec.js:31:23)

  ● TwelveDays › test verse sixth day six geese-a-laying

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the sixth day of Christmas my true love gave to me: six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the sixth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, and a Partridge in a Pear Tree.
    -

      35 |     const expectedVerseSix =
      36 |       'On the sixth day of Christmas my true love gave to me: six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 37 |     expect(recite(6)).toEqual(expectedVerseSix);
         |                       ^
      38 |   });
      39 |
      40 |   test('test verse seventh day seven swans-a-swimming', () => {

      at Object.toEqual (twelve-days.spec.js:37:23)

  ● TwelveDays › test verse seventh day seven swans-a-swimming

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the seventh day of Christmas my true love gave to me: seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the seventh day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, and a Partridge in a Pear Tree.
    -

      41 |     const expectedVerseSeven =
      42 |       'On the seventh day of Christmas my true love gave to me: seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 43 |     expect(recite(7)).toEqual(expectedVerseSeven);
         |                       ^
      44 |   });
      45 |
      46 |   test('test verse eighth day eight maids-a-milking', () => {

      at Object.toEqual (twelve-days.spec.js:43:23)

  ● TwelveDays › test verse eighth day eight maids-a-milking

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the eighth day of Christmas my true love gave to me: eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the eighth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, eight Maids-a-Milking, and a Partridge in a Pear Tree.
    -

      47 |     const expectedVerseEight =
      48 |       'On the eighth day of Christmas my true love gave to me: eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 49 |     expect(recite(8)).toEqual(expectedVerseEight);
         |                       ^
      50 |   });
      51 |
      52 |   test('test verse ninth day nine ladies dancing', () => {

      at Object.toEqual (twelve-days.spec.js:49:23)

  ● TwelveDays › test verse ninth day nine ladies dancing

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the ninth day of Christmas my true love gave to me: nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the ninth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, eight Maids-a-Milking, nine Ladies Dancing, and a Partridge in a Pear Tree.
    -

      53 |     const expectedVerseNine =
      54 |       'On the ninth day of Christmas my true love gave to me: nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 55 |     expect(recite(9)).toEqual(expectedVerseNine);
         |                       ^
      56 |   });
      57 |
      58 |   test('test verse tenth day ten lords-a-leaping', () => {

      at Object.toEqual (twelve-days.spec.js:55:23)

  ● TwelveDays › test verse tenth day ten lords-a-leaping

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the tenth day of Christmas my true love gave to me: ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the tenth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, eight Maids-a-Milking, nine Ladies Dancing, ten Lords-a-Leaping, and a Partridge in a Pear Tree.
    -

      59 |     const expectedVerseTen =
      60 |       'On the tenth day of Christmas my true love gave to me: ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 61 |     expect(recite(10)).toEqual(expectedVerseTen);
         |                        ^
      62 |   });
      63 |
      64 |   test('test verse eleventh day eleven pipers piping', () => {

      at Object.toEqual (twelve-days.spec.js:61:24)

  ● TwelveDays › test verse eleventh day eleven pipers piping

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the eleventh day of Christmas my true love gave to me: eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the eleventh day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, eight Maids-a-Milking, nine Ladies Dancing, ten Lords-a-Leaping, eleven Pipers Piping, and a Partridge in a Pear Tree.
    -

      65 |     const expectedVerseEleven =
      66 |       'On the eleventh day of Christmas my true love gave to me: eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 67 |     expect(recite(11)).toEqual(expectedVerseEleven);
         |                        ^
      68 |   });
      69 |
      70 |   test('test verse twelfth day twelve drummers drumming', () => {

      at Object.toEqual (twelve-days.spec.js:67:24)

  ● TwelveDays › test verse twelfth day twelve drummers drumming

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the twelfth day of Christmas my true love gave to me: twelve Drummers Drumming, eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the twelfth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, eight Maids-a-Milking, nine Ladies Dancing, ten Lords-a-Leaping, eleven Pipers Piping, twelve Drummers Drumming, and a Partridge in a Pear Tree.
    -

      71 |     const expectedVerseTwelve =
      72 |       'On the twelfth day of Christmas my true love gave to me: twelve Drummers Drumming, eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 73 |     expect(recite(12)).toEqual(expectedVerseTwelve);
         |                        ^
      74 |   });
      75 |
      76 |   test('test lyrics recites first three verses of the song', () => {

      at Object.toEqual (twelve-days.spec.js:73:24)

  ● TwelveDays › test lyrics recites first three verses of the song

    expect(received).toEqual(expected) // deep equality

    Expected: "On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.·
    On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.·
    On the third day of Christmas my true love gave to me: three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    "
    Received: ["On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.", "On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.", "On the third day of Christmas my true love gave to me: two Turtle Doves, three French Hens, and a Partridge in a Pear Tree."]

      79 |       'On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.\n\n' +
      80 |       'On the third day of Christmas my true love gave to me: three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 81 |     expect(recite(1, 3)).toEqual(expectedVerseOneToThree);
         |                          ^
      82 |   });
      83 |
      84 |   test('test lyrics recites three verses from the middle of the song', () => {

      at Object.toEqual (twelve-days.spec.js:81:26)

  ● TwelveDays › test lyrics recites three verses from the middle of the song

    expect(received).toEqual(expected) // deep equality

    Expected: "On the fourth day of Christmas my true love gave to me: four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the fifth day of Christmas my true love gave to me: five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the sixth day of Christmas my true love gave to me: six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    "
    Received: ["On the fourth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, and a Partridge in a Pear Tree.", "On the fifth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, and a Partridge in a Pear Tree.", "On the sixth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, and a Partridge in a Pear Tree."]

      87 |       'On the fifth day of Christmas my true love gave to me: five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n\n' +
      88 |       'On the sixth day of Christmas my true love gave to me: six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 89 |     expect(recite(4, 6)).toEqual(expectedVerseFourToSix);
         |                          ^
      90 |   });
      91 |
      92 |   test('test lyrics recites the whole song', () => {

      at Object.toEqual (twelve-days.spec.js:89:26)

  ● TwelveDays › test lyrics recites the whole song

    expect(received).toEqual(expected) // deep equality

    Expected: "On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.·
    On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.·
    On the third day of Christmas my true love gave to me: three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the fourth day of Christmas my true love gave to me: four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the fifth day of Christmas my true love gave to me: five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the sixth day of Christmas my true love gave to me: six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the seventh day of Christmas my true love gave to me: seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the eighth day of Christmas my true love gave to me: eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the ninth day of Christmas my true love gave to me: nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the tenth day of Christmas my true love gave to me: ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the eleventh day of Christmas my true love gave to me: eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the twelfth day of Christmas my true love gave to me: twelve Drummers Drumming, eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    "
    Received: ["On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.", "On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.", "On the third day of Christmas my true love gave to me: two Turtle Doves, three French Hens, and a Partridge in a Pear Tree.", "On the fourth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, and a Partridge in a Pear Tree.", "On the fifth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, and a Partridge in a Pear Tree.", "On the sixth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, and a Partridge in a Pear Tree.", "On the seventh day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, and a Partridge in a Pear Tree.", "On the eighth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, eight Maids-a-Milking, and a Partridge in a Pear Tree.", "On the ninth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, eight Maids-a-Milking, nine Ladies Dancing, and a Partridge in a Pear Tree.", "On the tenth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, eight Maids-a-Milking, nine Ladies Dancing, ten Lords-a-Leaping, and a Partridge in a Pear Tree.", …]

      104 |       'On the eleventh day of Christmas my true love gave to me: eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n\n' +
      105 |       'On the twelfth day of Christmas my true love gave to me: twelve Drummers Drumming, eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 106 |     expect(recite(1, 12)).toEqual(expectedSong);
          |                           ^
      107 |   });
      108 | });
      109 |

      at Object.toEqual (twelve-days.spec.js:106:27)

Test Suites: 1 failed, 1 total
Tests:       15 failed, 15 total
Snapshots:   0 total
Time:        1.561 s
Ran all test suites matching /.\/LICENSE|.\/babel.config.js|.\/node_modules|.\/package-lock.json|.\/package.json|.\/twelve-days.js|.\/twelve-days.spec.js/i.

```
####   
#### > test  
#### > jest ./*  
####   
#### FAIL ./twelve-days.spec.js  
####   TwelveDays  
####     ✕ test verse first day a partridge in a pear tree (23 ms)  
####     ✕ test verse second day two turtle doves (2 ms)  
####     ✕ test verse third day three french hens (7 ms)  
####     ✕ test verse fourth day four calling birds (5 ms)  
####     ✕ test verse fifth day five gold rings (7 ms)  
####     ✕ test verse sixth day six geese-a-laying (7 ms)  
####     ✕ test verse seventh day seven swans-a-swimming (6 ms)  
####     ✕ test verse eighth day eight maids-a-milking (7 ms)  
####     ✕ test verse ninth day nine ladies dancing (9 ms)  
####     ✕ test verse tenth day ten lords-a-leaping (12 ms)  
####     ✕ test verse eleventh day eleven pipers piping (11 ms)  
####     ✕ test verse twelfth day twelve drummers drumming (11 ms)  
####     ✕ test lyrics recites first three verses of the song (7 ms)  
####     ✕ test lyrics recites three verses from the middle of the song (2 ms)  
####     ✕ test lyrics recites the whole song (3 ms)  
####   
####   ● TwelveDays › test verse first day a partridge in a pear tree  
####   
####     expect(received).toEqual(expected) // deep equality  
####   
####     - Expected  - 1  
####     + Received  + 0  
####   
####       On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.  
####     -  
####   
####        5 |     const expectedVerseOne =  
####        6 |       'On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.\n';  
####     >  7 |     expect(recite(1)).toEqual(expectedVerseOne);  
####          |                       ^  
####        8 |   });  
####        9 |  
####       10 |   test('test verse second day two turtle doves', () => {  
####   
####       at Object.toEqual (twelve-days.spec.js:7:23)  
####   
####   ● TwelveDays › test verse second day two turtle doves  
####   
####     expect(received).toEqual(expected) // deep equality  
####   
####     - Expected  - 1  
####     + Received  + 0  
####   
####       On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.  
####     -  
####   
####       11 |     const expectedVerseTwo =  
####       12 |       'On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.\n';  
####     > 13 |     expect(recite(2)).toEqual(expectedVerseTwo);  
####          |                       ^  
####       14 |   });  
####       15 |  
####       16 |   test('test verse third day three french hens', () => {  
####   
####       at Object.toEqual (twelve-days.spec.js:13:23)  
####   
####   ● TwelveDays › test verse third day three french hens  
####   
####     expect(received).toEqual(expected) // deep equality  
####   
####     - Expected  - 2  
####     + Received  + 1  
####   
####     - On the third day of Christmas my true love gave to me: three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####     + On the third day of Christmas my true love gave to me: two Turtle Doves, three French Hens, and a Partridge in a Pear Tree.  
####     -  
####   
####       17 |     const expectedVerseThree =  
####       18 |       'On the third day of Christmas my true love gave to me: three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';  
####     > 19 |     expect(recite(3)).toEqual(expectedVerseThree);  
####          |                       ^  
####       20 |   });  
####       21 |  
####       22 |   test('test verse fourth day four calling birds', () => {  
####   
####       at Object.toEqual (twelve-days.spec.js:19:23)  
####   
####   ● TwelveDays › test verse fourth day four calling birds  
####   
####     expect(received).toEqual(expected) // deep equality  
####   
####     - Expected  - 2  
####     + Received  + 1  
####   
####     - On the fourth day of Christmas my true love gave to me: four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####     + On the fourth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, and a Partridge in a Pear Tree.  
####     -  
####   
####       23 |     const expectedVerseFour =  
####       24 |       'On the fourth day of Christmas my true love gave to me: four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';  
####     > 25 |     expect(recite(4)).toEqual(expectedVerseFour);  
####          |                       ^  
####       26 |   });  
####       27 |  
####       28 |   test('test verse fifth day five gold rings', () => {  
####   
####       at Object.toEqual (twelve-days.spec.js:25:23)  
####   
####   ● TwelveDays › test verse fifth day five gold rings  
####   
####     expect(received).toEqual(expected) // deep equality  
####   
####     - Expected  - 2  
####     + Received  + 1  
####   
####     - On the fifth day of Christmas my true love gave to me: five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####     + On the fifth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, and a Partridge in a Pear Tree.  
####     -  
####   
####       29 |     const expectedVerseFive =  
####       30 |       'On the fifth day of Christmas my true love gave to me: five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';  
####     > 31 |     expect(recite(5)).toEqual(expectedVerseFive);  
####          |                       ^  
####       32 |   });  
####       33 |  
####       34 |   test('test verse sixth day six geese-a-laying', () => {  
####   
####       at Object.toEqual (twelve-days.spec.js:31:23)  
####   
####   ● TwelveDays › test verse sixth day six geese-a-laying  
####   
####     expect(received).toEqual(expected) // deep equality  
####   
####     - Expected  - 2  
####     + Received  + 1  
####   
####     - On the sixth day of Christmas my true love gave to me: six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####     + On the sixth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, and a Partridge in a Pear Tree.  
####     -  
####   
####       35 |     const expectedVerseSix =  
####       36 |       'On the sixth day of Christmas my true love gave to me: six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';  
####     > 37 |     expect(recite(6)).toEqual(expectedVerseSix);  
####          |                       ^  
####       38 |   });  
####       39 |  
####       40 |   test('test verse seventh day seven swans-a-swimming', () => {  
####   
####       at Object.toEqual (twelve-days.spec.js:37:23)  
####   
####   ● TwelveDays › test verse seventh day seven swans-a-swimming  
####   
####     expect(received).toEqual(expected) // deep equality  
####   
####     - Expected  - 2  
####     + Received  + 1  
####   
####     - On the seventh day of Christmas my true love gave to me: seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####     + On the seventh day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, and a Partridge in a Pear Tree.  
####     -  
####   
####       41 |     const expectedVerseSeven =  
####       42 |       'On the seventh day of Christmas my true love gave to me: seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';  
####     > 43 |     expect(recite(7)).toEqual(expectedVerseSeven);  
####          |                       ^  
####       44 |   });  
####       45 |  
####       46 |   test('test verse eighth day eight maids-a-milking', () => {  
####   
####       at Object.toEqual (twelve-days.spec.js:43:23)  
####   
####   ● TwelveDays › test verse eighth day eight maids-a-milking  
####   
####     expect(received).toEqual(expected) // deep equality  
####   
####     - Expected  - 2  
####     + Received  + 1  
####   
####     - On the eighth day of Christmas my true love gave to me: eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####     + On the eighth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, eight Maids-a-Milking, and a Partridge in a Pear Tree.  
####     -  
####   
####       47 |     const expectedVerseEight =  
####       48 |       'On the eighth day of Christmas my true love gave to me: eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';  
####     > 49 |     expect(recite(8)).toEqual(expectedVerseEight);  
####          |                       ^  
####       50 |   });  
####       51 |  
####       52 |   test('test verse ninth day nine ladies dancing', () => {  
####   
####       at Object.toEqual (twelve-days.spec.js:49:23)  
####   
####   ● TwelveDays › test verse ninth day nine ladies dancing  
####   
####     expect(received).toEqual(expected) // deep equality  
####   
####     - Expected  - 2  
####     + Received  + 1  
####   
####     - On the ninth day of Christmas my true love gave to me: nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####     + On the ninth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, eight Maids-a-Milking, nine Ladies Dancing, and a Partridge in a Pear Tree.  
####     -  
####   
####       53 |     const expectedVerseNine =  
####       54 |       'On the ninth day of Christmas my true love gave to me: nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';  
####     > 55 |     expect(recite(9)).toEqual(expectedVerseNine);  
####          |                       ^  
####       56 |   });  
####       57 |  
####       58 |   test('test verse tenth day ten lords-a-leaping', () => {  
####   
####       at Object.toEqual (twelve-days.spec.js:55:23)  
####   
####   ● TwelveDays › test verse tenth day ten lords-a-leaping  
####   
####     expect(received).toEqual(expected) // deep equality  
####   
####     - Expected  - 2  
####     + Received  + 1  
####   
####     - On the tenth day of Christmas my true love gave to me: ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####     + On the tenth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, eight Maids-a-Milking, nine Ladies Dancing, ten Lords-a-Leaping, and a Partridge in a Pear Tree.  
####     -  
####   
####       59 |     const expectedVerseTen =  
####       60 |       'On the tenth day of Christmas my true love gave to me: ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';  
####     > 61 |     expect(recite(10)).toEqual(expectedVerseTen);  
####          |                        ^  
####       62 |   });  
####       63 |  
####       64 |   test('test verse eleventh day eleven pipers piping', () => {  
####   
####       at Object.toEqual (twelve-days.spec.js:61:24)  
####   
####   ● TwelveDays › test verse eleventh day eleven pipers piping  
####   
####     expect(received).toEqual(expected) // deep equality  
####   
####     - Expected  - 2  
####     + Received  + 1  
####   
####     - On the eleventh day of Christmas my true love gave to me: eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####     + On the eleventh day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, eight Maids-a-Milking, nine Ladies Dancing, ten Lords-a-Leaping, eleven Pipers Piping, and a Partridge in a Pear Tree.  
####     -  
####   
####       65 |     const expectedVerseEleven =  
####       66 |       'On the eleventh day of Christmas my true love gave to me: eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';  
####     > 67 |     expect(recite(11)).toEqual(expectedVerseEleven);  
####          |                        ^  
####       68 |   });  
####       69 |  
####       70 |   test('test verse twelfth day twelve drummers drumming', () => {  
####   
####       at Object.toEqual (twelve-days.spec.js:67:24)  
####   
####   ● TwelveDays › test verse twelfth day twelve drummers drumming  
####   
####     expect(received).toEqual(expected) // deep equality  
####   
####     - Expected  - 2  
####     + Received  + 1  
####   
####     - On the twelfth day of Christmas my true love gave to me: twelve Drummers Drumming, eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####     + On the twelfth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, eight Maids-a-Milking, nine Ladies Dancing, ten Lords-a-Leaping, eleven Pipers Piping, twelve Drummers Drumming, and a Partridge in a Pear Tree.  
####     -  
####   
####       71 |     const expectedVerseTwelve =  
####       72 |       'On the twelfth day of Christmas my true love gave to me: twelve Drummers Drumming, eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';  
####     > 73 |     expect(recite(12)).toEqual(expectedVerseTwelve);  
####          |                        ^  
####       74 |   });  
####       75 |  
####       76 |   test('test lyrics recites first three verses of the song', () => {  
####   
####       at Object.toEqual (twelve-days.spec.js:73:24)  
####   
####   ● TwelveDays › test lyrics recites first three verses of the song  
####   
####     expect(received).toEqual(expected) // deep equality  
####   
####     Expected: "On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.·  
####     On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.·  
####     On the third day of Christmas my true love gave to me: three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####     "  
####     Received: ["On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.", "On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.", "On the third day of Christmas my true love gave to me: two Turtle Doves, three French Hens, and a Partridge in a Pear Tree."]  
####   
####       79 |       'On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.\n\n' +  
####       80 |       'On the third day of Christmas my true love gave to me: three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';  
####     > 81 |     expect(recite(1, 3)).toEqual(expectedVerseOneToThree);  
####          |                          ^  
####       82 |   });  
####       83 |  
####       84 |   test('test lyrics recites three verses from the middle of the song', () => {  
####   
####       at Object.toEqual (twelve-days.spec.js:81:26)  
####   
####   ● TwelveDays › test lyrics recites three verses from the middle of the song  
####   
####     expect(received).toEqual(expected) // deep equality  
####   
####     Expected: "On the fourth day of Christmas my true love gave to me: four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·  
####     On the fifth day of Christmas my true love gave to me: five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·  
####     On the sixth day of Christmas my true love gave to me: six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####     "  
####     Received: ["On the fourth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, and a Partridge in a Pear Tree.", "On the fifth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, and a Partridge in a Pear Tree.", "On the sixth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, and a Partridge in a Pear Tree."]  
####   
####       87 |       'On the fifth day of Christmas my true love gave to me: five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n\n' +  
####       88 |       'On the sixth day of Christmas my true love gave to me: six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';  
####     > 89 |     expect(recite(4, 6)).toEqual(expectedVerseFourToSix);  
####          |                          ^  
####       90 |   });  
####       91 |  
####       92 |   test('test lyrics recites the whole song', () => {  
####   
####       at Object.toEqual (twelve-days.spec.js:89:26)  
####   
####   ● TwelveDays › test lyrics recites the whole song  
####   
####     expect(received).toEqual(expected) // deep equality  
####   
####     Expected: "On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.·  
####     On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.·  
####     On the third day of Christmas my true love gave to me: three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·  
####     On the fourth day of Christmas my true love gave to me: four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·  
####     On the fifth day of Christmas my true love gave to me: five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·  
####     On the sixth day of Christmas my true love gave to me: six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·  
####     On the seventh day of Christmas my true love gave to me: seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·  
####     On the eighth day of Christmas my true love gave to me: eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·  
####     On the ninth day of Christmas my true love gave to me: nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·  
####     On the tenth day of Christmas my true love gave to me: ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·  
####     On the eleventh day of Christmas my true love gave to me: eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·  
####     On the twelfth day of Christmas my true love gave to me: twelve Drummers Drumming, eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.  
####     "  
####     Received: ["On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.", "On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.", "On the third day of Christmas my true love gave to me: two Turtle Doves, three French Hens, and a Partridge in a Pear Tree.", "On the fourth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, and a Partridge in a Pear Tree.", "On the fifth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, and a Partridge in a Pear Tree.", "On the sixth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, and a Partridge in a Pear Tree.", "On the seventh day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, and a Partridge in a Pear Tree.", "On the eighth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, eight Maids-a-Milking, and a Partridge in a Pear Tree.", "On the ninth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, eight Maids-a-Milking, nine Ladies Dancing, and a Partridge in a Pear Tree.", "On the tenth day of Christmas my true love gave to me: two Turtle Doves, three French Hens, four Calling Birds, five Gold Rings, six Geese-a-Laying, seven Swans-a-Swimming, eight Maids-a-Milking, nine Ladies Dancing, ten Lords-a-Leaping, and a Partridge in a Pear Tree.", …]  
####   
####       104 |       'On the eleventh day of Christmas my true love gave to me: eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n\n' +  
####       105 |       'On the twelfth day of Christmas my true love gave to me: twelve Drummers Drumming, eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';  
####     > 106 |     expect(recite(1, 12)).toEqual(expectedSong);  
####           |                           ^  
####       107 |   });  
####       108 | });  
####       109 |  
####   
####       at Object.toEqual (twelve-days.spec.js:106:27)  
####   
#### Test Suites: 1 failed, 1 total  
#### Tests:       15 failed, 15 total  
#### Snapshots:   0 total  
#### Time:        1.561 s  
#### Ran all test suites matching /.\/LICENSE|.\/babel.config.js|.\/node_modules|.\/package-lock.json|.\/package.json|.\/twelve-days.js|.\/twelve-days.spec.js/i.  
#### ####  
####   
#### See the testing errors above.  
#### The tests are correct, don't try and change them.  
#### Fix the code in twelve-days.js to resolve the errors.  

twelve-days.js
```javascript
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
```

> Tokens: 9.3k sent, 459 received.  
> Applied edit to twelve-days.js  
```

> test
> jest ./*

FAIL ./twelve-days.spec.js
  TwelveDays
    ✕ test verse first day a partridge in a pear tree (6 ms)
    ✕ test verse second day two turtle doves (3 ms)
    ✕ test verse third day three french hens (1 ms)
    ✕ test verse fourth day four calling birds (1 ms)
    ✕ test verse fifth day five gold rings (2 ms)
    ✕ test verse sixth day six geese-a-laying (2 ms)
    ✕ test verse seventh day seven swans-a-swimming (2 ms)
    ✕ test verse eighth day eight maids-a-milking (2 ms)
    ✕ test verse ninth day nine ladies dancing (2 ms)
    ✕ test verse tenth day ten lords-a-leaping (18 ms)
    ✕ test verse eleventh day eleven pipers piping (1 ms)
    ✕ test verse twelfth day twelve drummers drumming (1 ms)
    ✕ test lyrics recites first three verses of the song (2 ms)
    ✕ test lyrics recites three verses from the middle of the song (1 ms)
    ✕ test lyrics recites the whole song (1 ms)

  ● TwelveDays › test verse first day a partridge in a pear tree

    expect(received).toEqual(expected) // deep equality

    - Expected  - 1
    + Received  + 0

      On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.
    -

       5 |     const expectedVerseOne =
       6 |       'On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.\n';
    >  7 |     expect(recite(1)).toEqual(expectedVerseOne);
         |                       ^
       8 |   });
       9 |
      10 |   test('test verse second day two turtle doves', () => {

      at Object.toEqual (twelve-days.spec.js:7:23)

  ● TwelveDays › test verse second day two turtle doves

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.
    + On the second day of Christmas my true love gave to me: and two Turtle Doves, a Partridge in a Pear Tree.
    -

      11 |     const expectedVerseTwo =
      12 |       'On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 13 |     expect(recite(2)).toEqual(expectedVerseTwo);
         |                       ^
      14 |   });
      15 |
      16 |   test('test verse third day three french hens', () => {

      at Object.toEqual (twelve-days.spec.js:13:23)

  ● TwelveDays › test verse third day three french hens

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the third day of Christmas my true love gave to me: three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the third day of Christmas my true love gave to me: and three French Hens, two Turtle Doves, a Partridge in a Pear Tree.
    -

      17 |     const expectedVerseThree =
      18 |       'On the third day of Christmas my true love gave to me: three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 19 |     expect(recite(3)).toEqual(expectedVerseThree);
         |                       ^
      20 |   });
      21 |
      22 |   test('test verse fourth day four calling birds', () => {

      at Object.toEqual (twelve-days.spec.js:19:23)

  ● TwelveDays › test verse fourth day four calling birds

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the fourth day of Christmas my true love gave to me: four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the fourth day of Christmas my true love gave to me: and four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.
    -

      23 |     const expectedVerseFour =
      24 |       'On the fourth day of Christmas my true love gave to me: four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 25 |     expect(recite(4)).toEqual(expectedVerseFour);
         |                       ^
      26 |   });
      27 |
      28 |   test('test verse fifth day five gold rings', () => {

      at Object.toEqual (twelve-days.spec.js:25:23)

  ● TwelveDays › test verse fifth day five gold rings

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the fifth day of Christmas my true love gave to me: five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the fifth day of Christmas my true love gave to me: and five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.
    -

      29 |     const expectedVerseFive =
      30 |       'On the fifth day of Christmas my true love gave to me: five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 31 |     expect(recite(5)).toEqual(expectedVerseFive);
         |                       ^
      32 |   });
      33 |
      34 |   test('test verse sixth day six geese-a-laying', () => {

      at Object.toEqual (twelve-days.spec.js:31:23)

  ● TwelveDays › test verse sixth day six geese-a-laying

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the sixth day of Christmas my true love gave to me: six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the sixth day of Christmas my true love gave to me: and six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.
    -

      35 |     const expectedVerseSix =
      36 |       'On the sixth day of Christmas my true love gave to me: six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 37 |     expect(recite(6)).toEqual(expectedVerseSix);
         |                       ^
      38 |   });
      39 |
      40 |   test('test verse seventh day seven swans-a-swimming', () => {

      at Object.toEqual (twelve-days.spec.js:37:23)

  ● TwelveDays › test verse seventh day seven swans-a-swimming

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the seventh day of Christmas my true love gave to me: seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the seventh day of Christmas my true love gave to me: and seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.
    -

      41 |     const expectedVerseSeven =
      42 |       'On the seventh day of Christmas my true love gave to me: seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 43 |     expect(recite(7)).toEqual(expectedVerseSeven);
         |                       ^
      44 |   });
      45 |
      46 |   test('test verse eighth day eight maids-a-milking', () => {

      at Object.toEqual (twelve-days.spec.js:43:23)

  ● TwelveDays › test verse eighth day eight maids-a-milking

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the eighth day of Christmas my true love gave to me: eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the eighth day of Christmas my true love gave to me: and eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.
    -

      47 |     const expectedVerseEight =
      48 |       'On the eighth day of Christmas my true love gave to me: eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 49 |     expect(recite(8)).toEqual(expectedVerseEight);
         |                       ^
      50 |   });
      51 |
      52 |   test('test verse ninth day nine ladies dancing', () => {

      at Object.toEqual (twelve-days.spec.js:49:23)

  ● TwelveDays › test verse ninth day nine ladies dancing

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the ninth day of Christmas my true love gave to me: nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the ninth day of Christmas my true love gave to me: and nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.
    -

      53 |     const expectedVerseNine =
      54 |       'On the ninth day of Christmas my true love gave to me: nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 55 |     expect(recite(9)).toEqual(expectedVerseNine);
         |                       ^
      56 |   });
      57 |
      58 |   test('test verse tenth day ten lords-a-leaping', () => {

      at Object.toEqual (twelve-days.spec.js:55:23)

  ● TwelveDays › test verse tenth day ten lords-a-leaping

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the tenth day of Christmas my true love gave to me: ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the tenth day of Christmas my true love gave to me: and ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.
    -

      59 |     const expectedVerseTen =
      60 |       'On the tenth day of Christmas my true love gave to me: ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 61 |     expect(recite(10)).toEqual(expectedVerseTen);
         |                        ^
      62 |   });
      63 |
      64 |   test('test verse eleventh day eleven pipers piping', () => {

      at Object.toEqual (twelve-days.spec.js:61:24)

  ● TwelveDays › test verse eleventh day eleven pipers piping

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the eleventh day of Christmas my true love gave to me: eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the eleventh day of Christmas my true love gave to me: and eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.
    -

      65 |     const expectedVerseEleven =
      66 |       'On the eleventh day of Christmas my true love gave to me: eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 67 |     expect(recite(11)).toEqual(expectedVerseEleven);
         |                        ^
      68 |   });
      69 |
      70 |   test('test verse twelfth day twelve drummers drumming', () => {

      at Object.toEqual (twelve-days.spec.js:67:24)

  ● TwelveDays › test verse twelfth day twelve drummers drumming

    expect(received).toEqual(expected) // deep equality

    - Expected  - 2
    + Received  + 1

    - On the twelfth day of Christmas my true love gave to me: twelve Drummers Drumming, eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    + On the twelfth day of Christmas my true love gave to me: and twelve Drummers Drumming, eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.
    -

      71 |     const expectedVerseTwelve =
      72 |       'On the twelfth day of Christmas my true love gave to me: twelve Drummers Drumming, eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 73 |     expect(recite(12)).toEqual(expectedVerseTwelve);
         |                        ^
      74 |   });
      75 |
      76 |   test('test lyrics recites first three verses of the song', () => {

      at Object.toEqual (twelve-days.spec.js:73:24)

  ● TwelveDays › test lyrics recites first three verses of the song

    expect(received).toEqual(expected) // deep equality

    Expected: "On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.·
    On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.·
    On the third day of Christmas my true love gave to me: three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    "
    Received: ["On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.", "On the second day of Christmas my true love gave to me: and two Turtle Doves, a Partridge in a Pear Tree.", "On the third day of Christmas my true love gave to me: and three French Hens, two Turtle Doves, a Partridge in a Pear Tree."]

      79 |       'On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.\n\n' +
      80 |       'On the third day of Christmas my true love gave to me: three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 81 |     expect(recite(1, 3)).toEqual(expectedVerseOneToThree);
         |                          ^
      82 |   });
      83 |
      84 |   test('test lyrics recites three verses from the middle of the song', () => {

      at Object.toEqual (twelve-days.spec.js:81:26)

  ● TwelveDays › test lyrics recites three verses from the middle of the song

    expect(received).toEqual(expected) // deep equality

    Expected: "On the fourth day of Christmas my true love gave to me: four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the fifth day of Christmas my true love gave to me: five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the sixth day of Christmas my true love gave to me: six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    "
    Received: ["On the fourth day of Christmas my true love gave to me: and four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.", "On the fifth day of Christmas my true love gave to me: and five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.", "On the sixth day of Christmas my true love gave to me: and six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree."]

      87 |       'On the fifth day of Christmas my true love gave to me: five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n\n' +
      88 |       'On the sixth day of Christmas my true love gave to me: six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 89 |     expect(recite(4, 6)).toEqual(expectedVerseFourToSix);
         |                          ^
      90 |   });
      91 |
      92 |   test('test lyrics recites the whole song', () => {

      at Object.toEqual (twelve-days.spec.js:89:26)

  ● TwelveDays › test lyrics recites the whole song

    expect(received).toEqual(expected) // deep equality

    Expected: "On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.·
    On the second day of Christmas my true love gave to me: two Turtle Doves, and a Partridge in a Pear Tree.·
    On the third day of Christmas my true love gave to me: three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the fourth day of Christmas my true love gave to me: four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the fifth day of Christmas my true love gave to me: five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the sixth day of Christmas my true love gave to me: six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the seventh day of Christmas my true love gave to me: seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the eighth day of Christmas my true love gave to me: eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the ninth day of Christmas my true love gave to me: nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the tenth day of Christmas my true love gave to me: ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the eleventh day of Christmas my true love gave to me: eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.·
    On the twelfth day of Christmas my true love gave to me: twelve Drummers Drumming, eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.
    "
    Received: ["On the first day of Christmas my true love gave to me: a Partridge in a Pear Tree.", "On the second day of Christmas my true love gave to me: and two Turtle Doves, a Partridge in a Pear Tree.", "On the third day of Christmas my true love gave to me: and three French Hens, two Turtle Doves, a Partridge in a Pear Tree.", "On the fourth day of Christmas my true love gave to me: and four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.", "On the fifth day of Christmas my true love gave to me: and five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.", "On the sixth day of Christmas my true love gave to me: and six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.", "On the seventh day of Christmas my true love gave to me: and seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.", "On the eighth day of Christmas my true love gave to me: and eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.", "On the ninth day of Christmas my true love gave to me: and nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.", "On the tenth day of Christmas my true love gave to me: and ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, a Partridge in a Pear Tree.", …]

      104 |       'On the eleventh day of Christmas my true love gave to me: eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n\n' +
      105 |       'On the twelfth day of Christmas my true love gave to me: twelve Drummers Drumming, eleven Pipers Piping, ten Lords-a-Leaping, nine Ladies Dancing, eight Maids-a-Milking, seven Swans-a-Swimming, six Geese-a-Laying, five Gold Rings, four Calling Birds, three French Hens, two Turtle Doves, and a Partridge in a Pear Tree.\n';
    > 106 |     expect(recite(1, 12)).toEqual(expectedSong);
          |                           ^
      107 |   });
      108 | });
      109 |

      at Object.toEqual (twelve-days.spec.js:106:27)

Test Suites: 1 failed, 1 total
Tests:       15 failed, 15 total
Snapshots:   0 total
Time:        1.954 s, estimated 2 s
Ran all test suites matching /.\/LICENSE|.\/babel.config.js|.\/node_modules|.\/package-lock.json|.\/package.json|.\/twelve-days.js|.\/twelve-days.spec.js/i.

```