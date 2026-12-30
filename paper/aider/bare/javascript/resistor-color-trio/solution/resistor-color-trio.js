//
// This is only a SKELETON file for the 'Resistor Color Trio' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class ResistorColorTrio {
  static label(colors) {
    const colorCodes = [
      'black',
      'brown',
      'red',
      'orange',
      'yellow',
      'green',
      'blue',
      'violet',
      'grey',
      'white',
    ];

    const validateColor = (color) => {
      const index = colorCodes.indexOf(color);
      if (index === -1) {
        throw new Error('invalid color');
      }
      return index;
    };

    const val1 = validateColor(colors[0]);
    const val2 = validateColor(colors[1]);
    const multiplier = validateColor(colors[2]);

    let value = (val1 * 10 + val2) * (10 ** multiplier);
    let unit = 'ohms';

    if (value >= 1000000000) {
      unit = 'gigaohms';
      value /= 1000000000;
    } else if (value >= 1000000) {
      unit = 'megaohms';
      value /= 1000000;
    } else if (value >= 1000) {
      unit = 'kiloohms';
      value /= 1000;
    }

    return `Resistor value: ${value} ${unit}`;
  }
}
