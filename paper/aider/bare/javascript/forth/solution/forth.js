//
// This is only a SKELETON file for the 'Forth' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class Forth {
  constructor() {
    this.stack = [];
  }

  evaluate(input) {
    const tokens = input
      .toLowerCase()
      .split(/\s+/)
      .filter((token) => token !== '');

    const definitions = {};

    let i = 0;
    while (i < tokens.length) {
      const token = tokens[i];

      if (token === ':') {
        // Define a new word
        i++;
        if (i >= tokens.length) {
          throw new Error('Unexpected end of input');
        }
        const wordName = tokens[i];
        
        // Check if trying to define a number
        if (/^-?\d+$/.test(wordName)) {
          throw new Error('Invalid definition name');
        }

        i++;
        const definition = [];
        while (i < tokens.length && tokens[i] !== ';') {
          definition.push(tokens[i]);
          i++;
        }
        if (i >= tokens.length) {
          throw new Error('Unexpected end of input');
        }
        // i is now at ';'
        i++; // consume ';'

        // Resolve the definition
        // We need to resolve tokens in the definition against current definitions
        const resolvedDefinition = definition.map((defToken) => {
          if (definitions[defToken]) {
            return definitions[defToken];
          }
          return [defToken];
        }).flat();

        definitions[wordName] = resolvedDefinition;
      } else {
        // Execute a command
        this.execute(token, definitions);
        i++;
      }
    }
  }

  execute(token, definitions) {
    // Check if it's a defined word
    if (definitions[token]) {
      definitions[token].forEach(defToken => this.execute(defToken, definitions));
      return;
    }

    // Check if it's a number
    if (/^-?\d+$/.test(token)) {
      this.stack.push(parseInt(token, 10));
      return;
    }

    // Check if it's an operator
    switch (token) {
      case '+':
        if (this.stack.length < 2) throw new Error('Stack too small');
        const b = this.stack.pop();
        const a = this.stack.pop();
        this.stack.push(a + b);
        break;
      case '-':
        if (this.stack.length < 2) throw new Error('Stack too small');
        const d = this.stack.pop();
        const c = this.stack.pop();
        this.stack.push(c - d);
        break;
      case '*':
        if (this.stack.length < 2) throw new Error('Stack too small');
        const f = this.stack.pop();
        const e = this.stack.pop();
        this.stack.push(e * f);
        break;
      case '/':
        if (this.stack.length < 2) throw new Error('Stack too small');
        const h = this.stack.pop();
        const g = this.stack.pop();
        if (h === 0) throw new Error('Division by zero');
        this.stack.push(Math.trunc(g / h));
        break;
      case 'dup':
        if (this.stack.length < 1) throw new Error('Stack too small');
        this.stack.push(this.stack[this.stack.length - 1]);
        break;
      case 'drop':
        if (this.stack.length < 1) throw new Error('Stack too small');
        this.stack.pop();
        break;
      case 'swap':
        if (this.stack.length < 2) throw new Error('Stack too small');
        const j = this.stack.pop();
        const k = this.stack.pop();
        this.stack.push(j);
        this.stack.push(k);
        break;
      case 'over':
        if (this.stack.length < 2) throw new Error('Stack too small');
        const m = this.stack[this.stack.length - 2];
        this.stack.push(m);
        break;
      default:
        throw new Error('Unknown command');
    }
  }

  get stack() {
    return this.stack;
  }
}
