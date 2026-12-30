//
// This is only a SKELETON file for the 'House' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class House {
  static verse(n) {
    const phrases = [
      'the house that Jack built.',
      'the malt that lay in',
      'the rat that ate',
      'the cat that killed',
      'the dog that worried',
      'the cow with the crumpled horn that tossed',
      'the maiden all forlorn that milked',
      'the man all tattered and torn that kissed',
      'the priest all shaven and shorn that married',
      'the rooster that crowed in the morn that woke',
      'the farmer sowing his corn that kept',
      'the horse and the hound and the horn that belonged to'
    ];

    let result = 'This is ';
    for (let i = n - 1; i >= 0; i--) {
      result += phrases[i];
      if (i > 0) {
        result += '\n';
      }
    }
    return result;
  }

  static verses(start, end) {
    const result = [];
    for (let i = start; i <= end; i++) {
      result.push(House.verse(i));
      result.push('');
    }
    return result;
  }
}
