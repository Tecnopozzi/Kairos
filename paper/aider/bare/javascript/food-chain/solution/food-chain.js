//
// This is only a SKELETON file for the 'Food Chain' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class Song {
  verse(n) {
    const animals = [
      'fly',
      'spider',
      'bird',
      'cat',
      'dog',
      'goat',
      'cow',
      'horse'
    ];

    const reactions = [
      '',
      'It wriggled and jiggled and tickled inside her.',
      'How absurd to swallow a bird!',
      'Imagine that, to swallow a cat!',
      'What a hog, to swallow a dog!',
      'Just opened her throat and swallowed a goat!',
      "I don't know how she swallowed a cow!",
      "She's dead, of course!"
    ];

    let lines = [];
    lines.push(`I know an old lady who swallowed a ${animals[n - 1]}.`);

    if (n === 8) {
      lines.push(reactions[n - 1]);
      return lines.join('\n') + '\n';
    }

    if (n > 1) {
      lines.push(reactions[n - 1]);
    }

    for (let i = n - 1; i > 0; i--) {
      let line = `She swallowed the ${animals[i]} to catch the ${animals[i - 1]}`;
      if (i - 1 === 1) { // spider
        line += ' that wriggled and jiggled and tickled inside her';
      }
      line += '.';
      lines.push(line);
    }

    lines.push("I don't know why she swallowed the fly. Perhaps she'll die.");

    return lines.join('\n') + '\n';
  }

  verses(start, end) {
    let result = '';
    for (let i = start; i <= end; i++) {
      result += this.verse(i);
    }
    return result;
  }
}
