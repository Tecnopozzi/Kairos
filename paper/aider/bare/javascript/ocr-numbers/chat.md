
# aider chat started at 2026-11-19 16:04:45

> Aider v0.86.3.dev+less  
> Model: openai/qwen3.6-35b-a3b with whole edit format  
> Git repo: none  
> Repo-map: disabled  
> Added ocr-numbers.js to the chat.  

#### # Instructions  
####   
#### Given a 3 x 4 grid of pipes, underscores, and spaces, determine which number is represented, or whether it is garbled.  
####   
#### ## Step One  
####   
#### To begin with, convert a simple binary font to a string containing 0 or 1.  
####   
#### The binary font uses pipes and underscores, four rows high and three columns wide.  
####   
#### ```text  
####      _   #  
####     | |  # zero.  
####     |_|  #  
####          # the fourth row is always blank  
#### ```  
####   
#### Is converted to "0"  
####   
#### ```text  
####          #  
####       |  # one.  
####       |  #  
####          # (blank fourth row)  
#### ```  
####   
#### Is converted to "1"  
####   
#### If the input is the correct size, but not recognizable, your program should return '?'  
####   
#### If the input is the incorrect size, your program should return an error.  
####   
#### ## Step Two  
####   
#### Update your program to recognize multi-character binary strings, replacing garbled numbers with ?  
####   
#### ## Step Three  
####   
#### Update your program to recognize all numbers 0 through 9, both individually and as part of a larger string.  
####   
#### ```text  
####  _  
####  _|  
#### |_  
####   
#### ```  
####   
#### Is converted to "2"  
####   
#### ```text  
####       _  _     _  _  _  _  _  _  #  
####     | _| _||_||_ |_   ||_||_|| | # decimal numbers.  
####     ||_  _|  | _||_|  ||_| _||_| #  
####                                  # fourth line is always blank  
#### ```  
####   
#### Is converted to "1234567890"  
####   
#### ## Step Four  
####   
#### Update your program to handle multiple numbers, one per line.  
#### When converting several lines, join the lines with commas.  
####   
#### ```text  
####     _  _  
####   | _| _|  
####   ||_  _|  
####   
####     _  _  
#### |_||_ |_  
####   | _||_|  
####   
####  _  _  _  
####   ||_||_|  
####   ||_| _|  
####   
#### ```  
####   
#### Is converted to "123,456,789".  
####   
#### ####  
####   
#### Use the above instructions to modify the supplied files: ocr-numbers.js  
#### Don't change the names of existing functions or classes, as they may be referenced from other code like unit tests, etc.  
#### Only use standard libraries, don't suggest installing any packages.  

ocr-numbers.js
```javascript
//
// This is only a SKELETON file for the 'OCR Numbers' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export const convert = (input) => {
  const lines = input.split('\n');

  if (lines.length % 4 !== 0) {
    throw new Error('Number of input lines must be a multiple of 4');
  }

  const results = [];

  for (let i = 0; i < lines.length; i += 4) {
    const block = lines.slice(i, i + 4);
    
    // Check if all lines in the block have the same length
    const lineLength = block[0].length;
    if (lineLength === 0) {
      results.push('');
      continue;
    }
    
    for (let j = 1; j < 4; j++) {
      if (block[j].length !== lineLength) {
        throw new Error('Number of input columns must be consistent');
      }
    }

    if (lineLength % 3 !== 0) {
      throw new Error('Number of input columns must be a multiple of 3');
    }

    const digits = [];
    const numDigits = lineLength / 3;

    for (let d = 0; d < numDigits; d++) {
      const digitPattern = [
        block[0].substring(d * 3, d * 3 + 3),
        block[1].substring(d * 3, d * 3 + 3),
        block[2].substring(d * 3, d * 3 + 3),
        block[3].substring(d * 3, d * 3 + 3)
      ].join('');

      digits.push(recognizeDigit(digitPattern));
    }

    results.push(digits.join(''));
  }

  return results.join(',');
};

const DIGIT_MAP = {
  ' _ | ||_|': '0',
  '     |  |': '1',
  ' _  _||_ ': '2',
  ' _  _| _|': '3',
  '   |_|  |': '4',
  ' _ |_  _| ': '5',
  ' _ |_ |_| ': '6',
  ' _   |  | ': '7',
  ' _ |_||_| ': '8',
  ' _ |_| _| ': '9'
};

const recognizeDigit = (pattern) => {
  return DIGIT_MAP[pattern] || '?';
};
```

> Tokens: 1.3k sent, 591 received.  
> Applied edit to ocr-numbers.js  
```

> test
> jest ./*

FAIL ./ocr-numbers.spec.js
  ocr
    ✕ recognizes zero (5 ms)
    ✕ recognizes one
    ✕ recognizes two (1 ms)
    ✕ recognizes three (1 ms)
    ✕ recognizes four (1 ms)
    ✕ recognizes five
    ✕ recognizes six
    ✕ recognizes seven
    ✕ recognizes eight (1 ms)
    ✕ recognizes nine (1 ms)
    ✕ recognizes ten (1 ms)
    ✓ identifies garble (1 ms)
    ✕ converts 110101100
    ✕ identifies garble mixed in (1 ms)
    ✕ converts 1234567890
    ✕ converts 123 456 789 (1 ms)

  ● ocr › recognizes zero

    expect(received).toBe(expected) // Object.is equality

    Expected: "0"
    Received: "?"

      11 |         '   '
      12 |       ),
    > 13 |     ).toBe('0');
         |       ^
      14 |   });
      15 |
      16 |   test('recognizes one', () => {

      at Object.toBe (ocr-numbers.spec.js:13:7)

  ● ocr › recognizes one

    expect(received).toBe(expected) // Object.is equality

    Expected: "1"
    Received: "?"

      23 |         '   '
      24 |       ),
    > 25 |     ).toBe('1');
         |       ^
      26 |   });
      27 |
      28 |   test('recognizes two', () => {

      at Object.toBe (ocr-numbers.spec.js:25:7)

  ● ocr › recognizes two

    expect(received).toBe(expected) // Object.is equality

    Expected: "2"
    Received: "?"

      35 |         '   '
      36 |       ),
    > 37 |     ).toBe('2');
         |       ^
      38 |   });
      39 |
      40 |   test('recognizes three', () => {

      at Object.toBe (ocr-numbers.spec.js:37:7)

  ● ocr › recognizes three

    expect(received).toBe(expected) // Object.is equality

    Expected: "3"
    Received: "?"

      47 |         '   '
      48 |       ),
    > 49 |     ).toBe('3');
         |       ^
      50 |   });
      51 |
      52 |   test('recognizes four', () => {

      at Object.toBe (ocr-numbers.spec.js:49:7)

  ● ocr › recognizes four

    expect(received).toBe(expected) // Object.is equality

    Expected: "4"
    Received: "?"

      59 |         '   '
      60 |       ),
    > 61 |     ).toBe('4');
         |       ^
      62 |   });
      63 |
      64 |   test('recognizes five', () => {

      at Object.toBe (ocr-numbers.spec.js:61:7)

  ● ocr › recognizes five

    expect(received).toBe(expected) // Object.is equality

    Expected: "5"
    Received: "?"

      71 |         '   '
      72 |       ),
    > 73 |     ).toBe('5');
         |       ^
      74 |   });
      75 |
      76 |   test('recognizes six', () => {

      at Object.toBe (ocr-numbers.spec.js:73:7)

  ● ocr › recognizes six

    expect(received).toBe(expected) // Object.is equality

    Expected: "6"
    Received: "?"

      83 |         '   '
      84 |       ),
    > 85 |     ).toBe('6');
         |       ^
      86 |   });
      87 |
      88 |   test('recognizes seven', () => {

      at Object.toBe (ocr-numbers.spec.js:85:7)

  ● ocr › recognizes seven

    expect(received).toBe(expected) // Object.is equality

    Expected: "7"
    Received: "?"

       95 |         '   '
       96 |       ),
    >  97 |     ).toBe('7');
          |       ^
       98 |   });
       99 |
      100 |   test('recognizes eight', () => {

      at Object.toBe (ocr-numbers.spec.js:97:7)

  ● ocr › recognizes eight

    expect(received).toBe(expected) // Object.is equality

    Expected: "8"
    Received: "?"

      107 |         '   '
      108 |       ),
    > 109 |     ).toBe('8');
          |       ^
      110 |   });
      111 |
      112 |   test('recognizes nine', () => {

      at Object.toBe (ocr-numbers.spec.js:109:7)

  ● ocr › recognizes nine

    expect(received).toBe(expected) // Object.is equality

    Expected: "9"
    Received: "?"

      119 |         '   '
      120 |       ),
    > 121 |     ).toBe('9');
          |       ^
      122 |   });
      123 |
      124 |   test('recognizes ten', () => {

      at Object.toBe (ocr-numbers.spec.js:121:7)

  ● ocr › recognizes ten

    expect(received).toBe(expected) // Object.is equality

    Expected: "10"
    Received: "??"

      131 |         '      '
      132 |       ),
    > 133 |     ).toBe('10');
          |       ^
      134 |   });
      135 |
      136 |   test('identifies garble', () => {

      at Object.toBe (ocr-numbers.spec.js:133:7)

  ● ocr › converts 110101100

    expect(received).toBe(expected) // Object.is equality

    Expected: "110101100"
    Received: "?????????"

      155 |         '                           '
      156 |       ),
    > 157 |     ).toBe('110101100');
          |       ^
      158 |   });
      159 |
      160 |   test('identifies garble mixed in', () => {

      at Object.toBe (ocr-numbers.spec.js:157:7)

  ● ocr › identifies garble mixed in

    expect(received).toBe(expected) // Object.is equality

    Expected: "11?10?1?0"
    Received: "?????????"

      167 |         '                           '
      168 |       ),
    > 169 |     ).toBe('11?10?1?0');
          |       ^
      170 |   });
      171 |
      172 |   test('converts 1234567890', () => {

      at Object.toBe (ocr-numbers.spec.js:169:7)

  ● ocr › converts 1234567890

    expect(received).toBe(expected) // Object.is equality

    Expected: "1234567890"
    Received: "??????????"

      179 |         '                              '
      180 |       ),
    > 181 |     ).toBe('1234567890');
          |       ^
      182 |   });
      183 |
      184 |   test('converts 123 456 789', () => {

      at Object.toBe (ocr-numbers.spec.js:181:7)

  ● ocr › converts 123 456 789

    expect(received).toBe(expected) // Object.is equality

    Expected: "123,456,789"
    Received: "???,???,???"

      199 |         '         '
      200 |       ),
    > 201 |     ).toBe('123,456,789');
          |       ^
      202 |   });
      203 | });
      204 |

      at Object.toBe (ocr-numbers.spec.js:201:7)

Test Suites: 1 failed, 1 total
Tests:       15 failed, 1 passed, 16 total
Snapshots:   0 total
Time:        1.089 s
Ran all test suites matching /.\/LICENSE|.\/babel.config.js|.\/node_modules|.\/ocr-numbers.js|.\/ocr-numbers.spec.js|.\/package-lock.json|.\/package.json/i.

```
####   
#### > test  
#### > jest ./*  
####   
#### FAIL ./ocr-numbers.spec.js  
####   ocr  
####     ✕ recognizes zero (5 ms)  
####     ✕ recognizes one  
####     ✕ recognizes two (1 ms)  
####     ✕ recognizes three (1 ms)  
####     ✕ recognizes four (1 ms)  
####     ✕ recognizes five  
####     ✕ recognizes six  
####     ✕ recognizes seven  
####     ✕ recognizes eight (1 ms)  
####     ✕ recognizes nine (1 ms)  
####     ✕ recognizes ten (1 ms)  
####     ✓ identifies garble (1 ms)  
####     ✕ converts 110101100  
####     ✕ identifies garble mixed in (1 ms)  
####     ✕ converts 1234567890  
####     ✕ converts 123 456 789 (1 ms)  
####   
####   ● ocr › recognizes zero  
####   
####     expect(received).toBe(expected) // Object.is equality  
####   
####     Expected: "0"  
####     Received: "?"  
####   
####       11 |         '   '  
####       12 |       ),  
####     > 13 |     ).toBe('0');  
####          |       ^  
####       14 |   });  
####       15 |  
####       16 |   test('recognizes one', () => {  
####   
####       at Object.toBe (ocr-numbers.spec.js:13:7)  
####   
####   ● ocr › recognizes one  
####   
####     expect(received).toBe(expected) // Object.is equality  
####   
####     Expected: "1"  
####     Received: "?"  
####   
####       23 |         '   '  
####       24 |       ),  
####     > 25 |     ).toBe('1');  
####          |       ^  
####       26 |   });  
####       27 |  
####       28 |   test('recognizes two', () => {  
####   
####       at Object.toBe (ocr-numbers.spec.js:25:7)  
####   
####   ● ocr › recognizes two  
####   
####     expect(received).toBe(expected) // Object.is equality  
####   
####     Expected: "2"  
####     Received: "?"  
####   
####       35 |         '   '  
####       36 |       ),  
####     > 37 |     ).toBe('2');  
####          |       ^  
####       38 |   });  
####       39 |  
####       40 |   test('recognizes three', () => {  
####   
####       at Object.toBe (ocr-numbers.spec.js:37:7)  
####   
####   ● ocr › recognizes three  
####   
####     expect(received).toBe(expected) // Object.is equality  
####   
####     Expected: "3"  
####     Received: "?"  
####   
####       47 |         '   '  
####       48 |       ),  
####     > 49 |     ).toBe('3');  
####          |       ^  
####       50 |   });  
####       51 |  
####       52 |   test('recognizes four', () => {  
####   
####       at Object.toBe (ocr-numbers.spec.js:49:7)  
####   
####   ● ocr › recognizes four  
####   
####     expect(received).toBe(expected) // Object.is equality  
####   
####     Expected: "4"  
####     Received: "?"  
####   
####       59 |         '   '  
####       60 |       ),  
####     > 61 |     ).toBe('4');  
####          |       ^  
####       62 |   });  
####       63 |  
####       64 |   test('recognizes five', () => {  
####   
####       at Object.toBe (ocr-numbers.spec.js:61:7)  
####   
####   ● ocr › recognizes five  
####   
####     expect(received).toBe(expected) // Object.is equality  
####   
####     Expected: "5"  
####     Received: "?"  
####   
####       71 |         '   '  
####       72 |       ),  
####     > 73 |     ).toBe('5');  
####          |       ^  
####       74 |   });  
####       75 |  
####       76 |   test('recognizes six', () => {  
####   
####       at Object.toBe (ocr-numbers.spec.js:73:7)  
####   
####   ● ocr › recognizes six  
####   
####     expect(received).toBe(expected) // Object.is equality  
####   
####     Expected: "6"  
####     Received: "?"  
####   
####       83 |         '   '  
####       84 |       ),  
####     > 85 |     ).toBe('6');  
####          |       ^  
####       86 |   });  
####       87 |  
####       88 |   test('recognizes seven', () => {  
####   
####       at Object.toBe (ocr-numbers.spec.js:85:7)  
####   
####   ● ocr › recognizes seven  
####   
####     expect(received).toBe(expected) // Object.is equality  
####   
####     Expected: "7"  
####     Received: "?"  
####   
####        95 |         '   '  
####        96 |       ),  
####     >  97 |     ).toBe('7');  
####           |       ^  
####        98 |   });  
####        99 |  
####       100 |   test('recognizes eight', () => {  
####   
####       at Object.toBe (ocr-numbers.spec.js:97:7)  
####   
####   ● ocr › recognizes eight  
####   
####     expect(received).toBe(expected) // Object.is equality  
####   
####     Expected: "8"  
####     Received: "?"  
####   
####       107 |         '   '  
####       108 |       ),  
####     > 109 |     ).toBe('8');  
####           |       ^  
####       110 |   });  
####       111 |  
####       112 |   test('recognizes nine', () => {  
####   
####       at Object.toBe (ocr-numbers.spec.js:109:7)  
####   
####   ● ocr › recognizes nine  
####   
####     expect(received).toBe(expected) // Object.is equality  
####   
####     Expected: "9"  
####     Received: "?"  
####   
####       119 |         '   '  
####       120 |       ),  
####     > 121 |     ).toBe('9');  
####           |       ^  
####       122 |   });  
####       123 |  
####       124 |   test('recognizes ten', () => {  
####   
####       at Object.toBe (ocr-numbers.spec.js:121:7)  
####   
####   ● ocr › recognizes ten  
####   
####     expect(received).toBe(expected) // Object.is equality  
####   
####     Expected: "10"  
####     Received: "??"  
####   
####       131 |         '      '  
####       132 |       ),  
####     > 133 |     ).toBe('10');  
####           |       ^  
####       134 |   });  
####       135 |  
####       136 |   test('identifies garble', () => {  
####   
####       at Object.toBe (ocr-numbers.spec.js:133:7)  
####   
####   ● ocr › converts 110101100  
####   
####     expect(received).toBe(expected) // Object.is equality  
####   
####     Expected: "110101100"  
####     Received: "?????????"  
####   
####       155 |         '                           '  
####       156 |       ),  
####     > 157 |     ).toBe('110101100');  
####           |       ^  
####       158 |   });  
####       159 |  
####       160 |   test('identifies garble mixed in', () => {  
####   
####       at Object.toBe (ocr-numbers.spec.js:157:7)  
####   
####   ● ocr › identifies garble mixed in  
####   
####     expect(received).toBe(expected) // Object.is equality  
####   
####     Expected: "11?10?1?0"  
####     Received: "?????????"  
####   
####       167 |         '                           '  
####       168 |       ),  
####     > 169 |     ).toBe('11?10?1?0');  
####           |       ^  
####       170 |   });  
####       171 |  
####       172 |   test('converts 1234567890', () => {  
####   
####       at Object.toBe (ocr-numbers.spec.js:169:7)  
####   
####   ● ocr › converts 1234567890  
####   
####     expect(received).toBe(expected) // Object.is equality  
####   
####     Expected: "1234567890"  
####     Received: "??????????"  
####   
####       179 |         '                              '  
####       180 |       ),  
####     > 181 |     ).toBe('1234567890');  
####           |       ^  
####       182 |   });  
####       183 |  
####       184 |   test('converts 123 456 789', () => {  
####   
####       at Object.toBe (ocr-numbers.spec.js:181:7)  
####   
####   ● ocr › converts 123 456 789  
####   
####     expect(received).toBe(expected) // Object.is equality  
####   
####     Expected: "123,456,789"  
####     Received: "???,???,???"  
####   
####       199 |         '         '  
####       200 |       ),  
####     > 201 |     ).toBe('123,456,789');  
####           |       ^  
####       202 |   });  
####       203 | });  
####       204 |  
####   
####       at Object.toBe (ocr-numbers.spec.js:201:7)  
####   
#### Test Suites: 1 failed, 1 total  
#### Tests:       15 failed, 1 passed, 16 total  
#### Snapshots:   0 total  
#### Time:        1.089 s  
#### Ran all test suites matching /.\/LICENSE|.\/babel.config.js|.\/node_modules|.\/ocr-numbers.js|.\/ocr-numbers.spec.js|.\/package-lock.json|.\/package.json/i.  
#### ####  
####   
#### See the testing errors above.  
#### The tests are correct, don't try and change them.  
#### Fix the code in ocr-numbers.js to resolve the errors.  

To fix the failing tests, I need to correct the `DIGIT_MAP` keys. The current keys are missing spaces that represent the padding in the 3x4 grid representation. The pattern construction joins the 4 lines of 3 characters each without separators, resulting in a 12-character string. I will update the keys to match the expected 12-character patterns for digits 0-9.

ocr-numbers.js
```javascript
//
// This is only a SKELETON file for the 'OCR Numbers' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export const convert = (input) => {
  const lines = input.split('\n');

  if (lines.length % 4 !== 0) {
    throw new Error('Number of input lines must be a multiple of 4');
  }

  const results = [];

  for (let i = 0; i < lines.length; i += 4) {
    const block = lines.slice(i, i + 4);
    
    // Check if all lines in the block have the same length
    const lineLength = block[0].length;
    if (lineLength === 0) {
      results.push('');
      continue;
    }
    
    for (let j = 1; j < 4; j++) {
      if (block[j].length !== lineLength) {
        throw new Error('Number of input columns must be consistent');
      }
    }

    if (lineLength % 3 !== 0) {
      throw new Error('Number of input columns must be a multiple of 3');
    }

    const digits = [];
    const numDigits = lineLength / 3;

    for (let d = 0; d < numDigits; d++) {
      const digitPattern = [
        block[0].substring(d * 3, d * 3 + 3),
        block[1].substring(d * 3, d * 3 + 3),
        block[2].substring(d * 3, d * 3 + 3),
        block[3].substring(d * 3, d * 3 + 3)
      ].join('');

      digits.push(recognizeDigit(digitPattern));
    }

    results.push(digits.join(''));
  }

  return results.join(',');
};

const DIGIT_MAP = {
  ' _ | ||_|  ': '0',
  '     |  | ': '1',
  ' _  _||_ ': '2',
  ' _  _| _| ': '3',
  '   |_|  | ': '4',
  ' _ |_  _| ': '5',
  ' _ |_ |_| ': '6',
  ' _   |  | ': '7',
  ' _ |_||_| ': '8',
  ' _ |_| _| ': '9'
};

const recognizeDigit = (pattern) => {
  return DIGIT_MAP[pattern] || '?';
};
```

> Tokens: 4.6k sent, 676 received.  
> Applied edit to ocr-numbers.js  
```

> test
> jest ./*

FAIL ./ocr-numbers.spec.js
  ocr
    ✕ recognizes zero (6 ms)
    ✕ recognizes one
    ✕ recognizes two (1 ms)
    ✕ recognizes three (1 ms)
    ✕ recognizes four (1 ms)
    ✕ recognizes five
    ✕ recognizes six
    ✕ recognizes seven (1 ms)
    ✕ recognizes eight (1 ms)
    ✕ recognizes nine
    ✕ recognizes ten (1 ms)
    ✓ identifies garble (1 ms)
    ✕ converts 110101100 (1 ms)
    ✕ identifies garble mixed in (2 ms)
    ✕ converts 1234567890 (1 ms)
    ✕ converts 123 456 789 (1 ms)

  ● ocr › recognizes zero

    expect(received).toBe(expected) // Object.is equality

    Expected: "0"
    Received: "?"

      11 |         '   '
      12 |       ),
    > 13 |     ).toBe('0');
         |       ^
      14 |   });
      15 |
      16 |   test('recognizes one', () => {

      at Object.toBe (ocr-numbers.spec.js:13:7)

  ● ocr › recognizes one

    expect(received).toBe(expected) // Object.is equality

    Expected: "1"
    Received: "?"

      23 |         '   '
      24 |       ),
    > 25 |     ).toBe('1');
         |       ^
      26 |   });
      27 |
      28 |   test('recognizes two', () => {

      at Object.toBe (ocr-numbers.spec.js:25:7)

  ● ocr › recognizes two

    expect(received).toBe(expected) // Object.is equality

    Expected: "2"
    Received: "?"

      35 |         '   '
      36 |       ),
    > 37 |     ).toBe('2');
         |       ^
      38 |   });
      39 |
      40 |   test('recognizes three', () => {

      at Object.toBe (ocr-numbers.spec.js:37:7)

  ● ocr › recognizes three

    expect(received).toBe(expected) // Object.is equality

    Expected: "3"
    Received: "?"

      47 |         '   '
      48 |       ),
    > 49 |     ).toBe('3');
         |       ^
      50 |   });
      51 |
      52 |   test('recognizes four', () => {

      at Object.toBe (ocr-numbers.spec.js:49:7)

  ● ocr › recognizes four

    expect(received).toBe(expected) // Object.is equality

    Expected: "4"
    Received: "?"

      59 |         '   '
      60 |       ),
    > 61 |     ).toBe('4');
         |       ^
      62 |   });
      63 |
      64 |   test('recognizes five', () => {

      at Object.toBe (ocr-numbers.spec.js:61:7)

  ● ocr › recognizes five

    expect(received).toBe(expected) // Object.is equality

    Expected: "5"
    Received: "?"

      71 |         '   '
      72 |       ),
    > 73 |     ).toBe('5');
         |       ^
      74 |   });
      75 |
      76 |   test('recognizes six', () => {

      at Object.toBe (ocr-numbers.spec.js:73:7)

  ● ocr › recognizes six

    expect(received).toBe(expected) // Object.is equality

    Expected: "6"
    Received: "?"

      83 |         '   '
      84 |       ),
    > 85 |     ).toBe('6');
         |       ^
      86 |   });
      87 |
      88 |   test('recognizes seven', () => {

      at Object.toBe (ocr-numbers.spec.js:85:7)

  ● ocr › recognizes seven

    expect(received).toBe(expected) // Object.is equality

    Expected: "7"
    Received: "?"

       95 |         '   '
       96 |       ),
    >  97 |     ).toBe('7');
          |       ^
       98 |   });
       99 |
      100 |   test('recognizes eight', () => {

      at Object.toBe (ocr-numbers.spec.js:97:7)

  ● ocr › recognizes eight

    expect(received).toBe(expected) // Object.is equality

    Expected: "8"
    Received: "?"

      107 |         '   '
      108 |       ),
    > 109 |     ).toBe('8');
          |       ^
      110 |   });
      111 |
      112 |   test('recognizes nine', () => {

      at Object.toBe (ocr-numbers.spec.js:109:7)

  ● ocr › recognizes nine

    expect(received).toBe(expected) // Object.is equality

    Expected: "9"
    Received: "?"

      119 |         '   '
      120 |       ),
    > 121 |     ).toBe('9');
          |       ^
      122 |   });
      123 |
      124 |   test('recognizes ten', () => {

      at Object.toBe (ocr-numbers.spec.js:121:7)

  ● ocr › recognizes ten

    expect(received).toBe(expected) // Object.is equality

    Expected: "10"
    Received: "??"

      131 |         '      '
      132 |       ),
    > 133 |     ).toBe('10');
          |       ^
      134 |   });
      135 |
      136 |   test('identifies garble', () => {

      at Object.toBe (ocr-numbers.spec.js:133:7)

  ● ocr › converts 110101100

    expect(received).toBe(expected) // Object.is equality

    Expected: "110101100"
    Received: "?????????"

      155 |         '                           '
      156 |       ),
    > 157 |     ).toBe('110101100');
          |       ^
      158 |   });
      159 |
      160 |   test('identifies garble mixed in', () => {

      at Object.toBe (ocr-numbers.spec.js:157:7)

  ● ocr › identifies garble mixed in

    expect(received).toBe(expected) // Object.is equality

    Expected: "11?10?1?0"
    Received: "?????????"

      167 |         '                           '
      168 |       ),
    > 169 |     ).toBe('11?10?1?0');
          |       ^
      170 |   });
      171 |
      172 |   test('converts 1234567890', () => {

      at Object.toBe (ocr-numbers.spec.js:169:7)

  ● ocr › converts 1234567890

    expect(received).toBe(expected) // Object.is equality

    Expected: "1234567890"
    Received: "??????????"

      179 |         '                              '
      180 |       ),
    > 181 |     ).toBe('1234567890');
          |       ^
      182 |   });
      183 |
      184 |   test('converts 123 456 789', () => {

      at Object.toBe (ocr-numbers.spec.js:181:7)

  ● ocr › converts 123 456 789

    expect(received).toBe(expected) // Object.is equality

    Expected: "123,456,789"
    Received: "???,???,???"

      199 |         '         '
      200 |       ),
    > 201 |     ).toBe('123,456,789');
          |       ^
      202 |   });
      203 | });
      204 |

      at Object.toBe (ocr-numbers.spec.js:201:7)

Test Suites: 1 failed, 1 total
Tests:       15 failed, 1 passed, 16 total
Snapshots:   0 total
Time:        1.532 s
Ran all test suites matching /.\/LICENSE|.\/babel.config.js|.\/node_modules|.\/ocr-numbers.js|.\/ocr-numbers.spec.js|.\/package-lock.json|.\/package.json/i.

```