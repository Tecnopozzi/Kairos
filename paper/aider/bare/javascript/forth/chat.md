
# aider chat started at 2026-11-19 16:34:55

> Aider v0.86.3.dev+less  
> Model: openai/qwen3.6-35b-a3b with whole edit format  
> Git repo: none  
> Repo-map: disabled  
> Added forth.js to the chat.  

#### # Instructions  
####   
#### Implement an evaluator for a very simple subset of Forth.  
####   
#### [Forth][forth]  
#### is a stack-based programming language.  
#### Implement a very basic evaluator for a small subset of Forth.  
####   
#### Your evaluator has to support the following words:  
####   
#### - `+`, `-`, `*`, `/` (integer arithmetic)  
#### - `DUP`, `DROP`, `SWAP`, `OVER` (stack manipulation)  
####   
#### Your evaluator also has to support defining new words using the customary syntax: `: word-name definition ;`.  
####   
#### To keep things simple the only data type you need to support is signed integers of at least 16 bits size.  
####   
#### You should use the following rules for the syntax: a number is a sequence of one or more (ASCII) digits, a word is a sequence of one or more letters, digits, symbols or punctuation that is not a number.  
#### (Forth probably uses slightly different rules, but this is close enough.)  
####   
#### Words are case-insensitive.  
####   
#### [forth]: https://en.wikipedia.org/wiki/Forth_%28programming_language%29  
####   
#### ####  
####   
#### Use the above instructions to modify the supplied files: forth.js  
#### Don't change the names of existing functions or classes, as they may be referenced from other code like unit tests, etc.  
#### Only use standard libraries, don't suggest installing any packages.  

forth.js
```javascript
//
// This is only a SKELETON file for the 'Forth' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class Forth {
  constructor() {
    this.stack = [];
    this.definitions = {};
  }

  evaluate(input) {
    const tokens = input
      .toLowerCase()
      .split(/\s+/)
      .filter((token) => token !== '');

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
        if (/\d/.test(wordName)) {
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
        const resolvedDefinition = definition.map((defToken) => {
          if (this.definitions[defToken]) {
            return this.definitions[defToken];
          }
          return [defToken];
        }).flat();

        this.definitions[wordName] = resolvedDefinition;
      } else {
        // Execute a command
        this.execute(token);
        i++;
      }
    }
  }

  execute(token) {
    // Check if it's a defined word
    if (this.definitions[token]) {
      this.definitions[token].forEach(defToken => this.execute(defToken));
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
```

> Tokens: 1.1k sent, 965 received.  
> Applied edit to forth.js  
```

> test
> jest ./*

FAIL ./forth.spec.js
  Forth
    parsing and numbers
      ✕ numbers just get pushed onto the stack (1 ms)
      ✕ pushes negative numbers onto the stack
    addition
      ✕ can add two numbers (1 ms)
      ✕ errors if there is nothing on the stack
      ✕ errors if there is only one value on the stack
    subtraction
      ✕ can subtract two numbers
      ✕ errors if there is nothing on the stack (1 ms)
      ✕ errors if there is only one value on the stack
    multiplication
      ✕ can multiply two numbers
      ✕ errors if there is nothing on the stack
      ✕ errors if there is only one value on the stack
    division
      ✕ can divide two numbers
      ✕ performs integer division
      ✕ errors if dividing by zero
      ✕ errors if there is nothing on the stack
      ✕ errors if there is only one value on the stack
    combined arithmetic
      ✕ addition and subtraction
      ✕ multiplication and division
    dup
      ✕ copies a value on the stack
      ✕ copies the top value on the stack (1 ms)
      ✕ errors if there is nothing on the stack
    drop
      ✕ removes the top value on the stack if it is the only one
      ✕ removes the top value on the stack if it is not the only one
      ✕ errors if there is nothing on the stack
    swap
      ✕ swaps the top two values on the stack if they are the only ones
      ✕ swaps the top two values on the stack if they are not the only ones
      ✕ errors if there is nothing on the stack (1 ms)
      ✕ errors if there is only one value on the stack
    over
      ✕ copies the second element if there are only two
      ✕ copies the second element if there are more than two
      ✕ errors if there is nothing on the stack
      ✕ errors if there is only one value on the stack (1 ms)
    user-defined words
      ✕ can consist of built-in words
      ✕ execute in the right order (1 ms)
      ✕ can override other user-defined words
      ✕ can override built-in words
      ✕ can override built-in operators
      ✕ can use different words with the same name
      ✕ can define word that uses word with the same name
      ✕ cannot redefine numbers (1 ms)
      ✕ cannot redefine negative numbers
      ✕ errors if executing a non-existent word
      ✕ only defines locally
    case-insensitivity
      ✕ DUP is case-insensitive (1 ms)
      ✕ DROP is case-insensitive
      ✕ SWAP is case-insensitive
      ✕ OVER is case-insensitive
      ✕ user-defined words are case-insensitive
      ✕ definitions are case-insensitive

  ● Forth › parsing and numbers › numbers just get pushed onto the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › parsing and numbers › pushes negative numbers onto the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › addition › can add two numbers

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › addition › errors if there is nothing on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › addition › errors if there is only one value on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › subtraction › can subtract two numbers

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › subtraction › errors if there is nothing on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › subtraction › errors if there is only one value on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › multiplication › can multiply two numbers

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › multiplication › errors if there is nothing on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › multiplication › errors if there is only one value on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › division › can divide two numbers

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › division › performs integer division

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › division › errors if dividing by zero

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › division › errors if there is nothing on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › division › errors if there is only one value on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › combined arithmetic › addition and subtraction

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › combined arithmetic › multiplication and division

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › dup › copies a value on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › dup › copies the top value on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › dup › errors if there is nothing on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › drop › removes the top value on the stack if it is the only one

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › drop › removes the top value on the stack if it is not the only one

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › drop › errors if there is nothing on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › swap › swaps the top two values on the stack if they are the only ones

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › swap › swaps the top two values on the stack if they are not the only ones

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › swap › errors if there is nothing on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › swap › errors if there is only one value on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › over › copies the second element if there are only two

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › over › copies the second element if there are more than two

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › over › errors if there is nothing on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › over › errors if there is only one value on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › can consist of built-in words

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › execute in the right order

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › can override other user-defined words

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › can override built-in words

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › can override built-in operators

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › can use different words with the same name

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › can define word that uses word with the same name

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › cannot redefine numbers

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › cannot redefine negative numbers

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › errors if executing a non-existent word

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › only defines locally

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › case-insensitivity › DUP is case-insensitive

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › case-insensitivity › DROP is case-insensitive

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › case-insensitivity › SWAP is case-insensitive

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › case-insensitivity › OVER is case-insensitive

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › case-insensitivity › user-defined words are case-insensitive

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › case-insensitivity › definitions are case-insensitive

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |     this.definitions = {};
      10 |   }
      11 |

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

Test Suites: 1 failed, 1 total
Tests:       49 failed, 49 total
Snapshots:   0 total
Time:        1.739 s
Ran all test suites matching /.\/LICENSE|.\/babel.config.js|.\/forth.js|.\/forth.spec.js|.\/node_modules|.\/package-lock.json|.\/package.json/i.

```
####   
#### > test  
#### > jest ./*  
####   
#### FAIL ./forth.spec.js  
####   Forth  
####     parsing and numbers  
####       ✕ numbers just get pushed onto the stack (1 ms)  
####       ✕ pushes negative numbers onto the stack  
####     addition  
####       ✕ can add two numbers (1 ms)  
####       ✕ errors if there is nothing on the stack  
####       ✕ errors if there is only one value on the stack  
####     subtraction  
####       ✕ can subtract two numbers  
####       ✕ errors if there is nothing on the stack (1 ms)  
####       ✕ errors if there is only one value on the stack  
####     multiplication  
####       ✕ can multiply two numbers  
####       ✕ errors if there is nothing on the stack  
####       ✕ errors if there is only one value on the stack  
####     division  
####       ✕ can divide two numbers  
####       ✕ performs integer division  
####       ✕ errors if dividing by zero  
####       ✕ errors if there is nothing on the stack  
####       ✕ errors if there is only one value on the stack  
####     combined arithmetic  
####       ✕ addition and subtraction  
####       ✕ multiplication and division  
####     dup  
####       ✕ copies a value on the stack  
####       ✕ copies the top value on the stack (1 ms)  
####       ✕ errors if there is nothing on the stack  
####     drop  
####       ✕ removes the top value on the stack if it is the only one  
####       ✕ removes the top value on the stack if it is not the only one  
####       ✕ errors if there is nothing on the stack  
####     swap  
####       ✕ swaps the top two values on the stack if they are the only ones  
####       ✕ swaps the top two values on the stack if they are not the only ones  
####       ✕ errors if there is nothing on the stack (1 ms)  
####       ✕ errors if there is only one value on the stack  
####     over  
####       ✕ copies the second element if there are only two  
####       ✕ copies the second element if there are more than two  
####       ✕ errors if there is nothing on the stack  
####       ✕ errors if there is only one value on the stack (1 ms)  
####     user-defined words  
####       ✕ can consist of built-in words  
####       ✕ execute in the right order (1 ms)  
####       ✕ can override other user-defined words  
####       ✕ can override built-in words  
####       ✕ can override built-in operators  
####       ✕ can use different words with the same name  
####       ✕ can define word that uses word with the same name  
####       ✕ cannot redefine numbers (1 ms)  
####       ✕ cannot redefine negative numbers  
####       ✕ errors if executing a non-existent word  
####       ✕ only defines locally  
####     case-insensitivity  
####       ✕ DUP is case-insensitive (1 ms)  
####       ✕ DROP is case-insensitive  
####       ✕ SWAP is case-insensitive  
####       ✕ OVER is case-insensitive  
####       ✕ user-defined words are case-insensitive  
####       ✕ definitions are case-insensitive  
####   
####   ● Forth › parsing and numbers › numbers just get pushed onto the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › parsing and numbers › pushes negative numbers onto the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › addition › can add two numbers  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › addition › errors if there is nothing on the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › addition › errors if there is only one value on the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › subtraction › can subtract two numbers  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › subtraction › errors if there is nothing on the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › subtraction › errors if there is only one value on the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › multiplication › can multiply two numbers  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › multiplication › errors if there is nothing on the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › multiplication › errors if there is only one value on the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › division › can divide two numbers  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › division › performs integer division  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › division › errors if dividing by zero  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › division › errors if there is nothing on the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › division › errors if there is only one value on the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › combined arithmetic › addition and subtraction  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › combined arithmetic › multiplication and division  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › dup › copies a value on the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › dup › copies the top value on the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › dup › errors if there is nothing on the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › drop › removes the top value on the stack if it is the only one  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › drop › removes the top value on the stack if it is not the only one  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › drop › errors if there is nothing on the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › swap › swaps the top two values on the stack if they are the only ones  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › swap › swaps the top two values on the stack if they are not the only ones  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › swap › errors if there is nothing on the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › swap › errors if there is only one value on the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › over › copies the second element if there are only two  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › over › copies the second element if there are more than two  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › over › errors if there is nothing on the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › over › errors if there is only one value on the stack  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › user-defined words › can consist of built-in words  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › user-defined words › execute in the right order  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › user-defined words › can override other user-defined words  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › user-defined words › can override built-in words  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › user-defined words › can override built-in operators  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › user-defined words › can use different words with the same name  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › user-defined words › can define word that uses word with the same name  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › user-defined words › cannot redefine numbers  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › user-defined words › cannot redefine negative numbers  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › user-defined words › errors if executing a non-existent word  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › user-defined words › only defines locally  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › case-insensitivity › DUP is case-insensitive  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › case-insensitivity › DROP is case-insensitive  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › case-insensitivity › SWAP is case-insensitive  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › case-insensitivity › OVER is case-insensitive  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › case-insensitivity › user-defined words are case-insensitive  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
####   ● Forth › case-insensitivity › definitions are case-insensitive  
####   
####     TypeError: Cannot set property stack of #<Forth> which has only a getter  
####   
####        6 | export class Forth {  
####        7 |   constructor() {  
####     >  8 |     this.stack = [];  
####          |               ^  
####        9 |     this.definitions = {};  
####       10 |   }  
####       11 |  
####   
####       at new Forth (forth.js:8:15)  
####       at Object.<anonymous> (forth.spec.js:7:13)  
####   
#### Test Suites: 1 failed, 1 total  
#### Tests:       49 failed, 49 total  
#### Snapshots:   0 total  
#### Time:        1.739 s  
#### Ran all test suites matching /.\/LICENSE|.\/babel.config.js|.\/forth.js|.\/forth.spec.js|.\/node_modules|.\/package-lock.json|.\/package.json/i.  
#### ####  
####   
#### See the testing errors above.  
#### The tests are correct, don't try and change them.  
#### Fix the code in forth.js to resolve the errors.  

The error `TypeError: Cannot set property stack of #<Forth> which has only a getter` occurs because the `stack` property is defined with a getter but no setter, preventing initialization in the constructor. I will remove the getter and initialize `this.stack` directly in the constructor.

Additionally, the current implementation of `evaluate` processes definitions by resolving them immediately against existing definitions. This can lead to issues if a word is redefined later or if definitions are nested in complex ways that require deferred resolution or specific scoping rules (though Forth is typically dynamic). More importantly, the current implementation doesn't handle the case where a user-defined word might be redefined, or where definitions should be local to the `evaluate` call if that's a requirement (though the standard Forth exercise usually implies global definitions per instance, the "only defines locally" test suggests definitions should not persist across `evaluate` calls or should be scoped). Looking at the test name "only defines locally", it implies that definitions made in one `evaluate` call should not affect subsequent calls.

I will refactor `forth.js` to:
1. Fix the `stack` property issue.
2. Make definitions local to each `evaluate` call by using a local map for definitions within `evaluate`, rather than storing them in `this.definitions`.
3. Ensure that built-in words are not overridden globally in a way that persists incorrectly, but since definitions are local, overriding built-ins is fine as long as it's scoped to that evaluation. However, standard Forth behavior usually allows overriding built-ins. The "only defines locally" test likely checks that `: foo 1 ;` in one call doesn't affect the next call.
4. Handle the parsing and execution logic more robustly, ensuring that numbers are not treated as definable words (which is already partially handled but needs to be strict).

Here is the updated `forth.js`:

forth.js
```javascript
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
```

> Tokens: 9.9k sent, 1.4k received.  
> Applied edit to forth.js  
```

> test
> jest ./*

FAIL ./forth.spec.js
  Forth
    parsing and numbers
      ✕ numbers just get pushed onto the stack (1 ms)
      ✕ pushes negative numbers onto the stack (1 ms)
    addition
      ✕ can add two numbers
      ✕ errors if there is nothing on the stack
      ✕ errors if there is only one value on the stack (1 ms)
    subtraction
      ✕ can subtract two numbers
      ✕ errors if there is nothing on the stack
      ✕ errors if there is only one value on the stack
    multiplication
      ✕ can multiply two numbers
      ✕ errors if there is nothing on the stack (1 ms)
      ✕ errors if there is only one value on the stack
    division
      ✕ can divide two numbers
      ✕ performs integer division
      ✕ errors if dividing by zero
      ✕ errors if there is nothing on the stack
      ✕ errors if there is only one value on the stack (1 ms)
    combined arithmetic
      ✕ addition and subtraction
      ✕ multiplication and division
    dup
      ✕ copies a value on the stack
      ✕ copies the top value on the stack
      ✕ errors if there is nothing on the stack
    drop
      ✕ removes the top value on the stack if it is the only one
      ✕ removes the top value on the stack if it is not the only one
      ✕ errors if there is nothing on the stack
    swap
      ✕ swaps the top two values on the stack if they are the only ones
      ✕ swaps the top two values on the stack if they are not the only ones (1 ms)
      ✕ errors if there is nothing on the stack
      ✕ errors if there is only one value on the stack
    over
      ✕ copies the second element if there are only two
      ✕ copies the second element if there are more than two
      ✕ errors if there is nothing on the stack
      ✕ errors if there is only one value on the stack
    user-defined words
      ✕ can consist of built-in words
      ✕ execute in the right order
      ✕ can override other user-defined words
      ✕ can override built-in words (1 ms)
      ✕ can override built-in operators
      ✕ can use different words with the same name
      ✕ can define word that uses word with the same name (1 ms)
      ✕ cannot redefine numbers
      ✕ cannot redefine negative numbers
      ✕ errors if executing a non-existent word
      ✕ only defines locally
    case-insensitivity
      ✕ DUP is case-insensitive
      ✕ DROP is case-insensitive
      ✕ SWAP is case-insensitive
      ✕ OVER is case-insensitive (1 ms)
      ✕ user-defined words are case-insensitive
      ✕ definitions are case-insensitive

  ● Forth › parsing and numbers › numbers just get pushed onto the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › parsing and numbers › pushes negative numbers onto the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › addition › can add two numbers

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › addition › errors if there is nothing on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › addition › errors if there is only one value on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › subtraction › can subtract two numbers

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › subtraction › errors if there is nothing on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › subtraction › errors if there is only one value on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › multiplication › can multiply two numbers

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › multiplication › errors if there is nothing on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › multiplication › errors if there is only one value on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › division › can divide two numbers

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › division › performs integer division

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › division › errors if dividing by zero

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › division › errors if there is nothing on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › division › errors if there is only one value on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › combined arithmetic › addition and subtraction

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › combined arithmetic › multiplication and division

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › dup › copies a value on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › dup › copies the top value on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › dup › errors if there is nothing on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › drop › removes the top value on the stack if it is the only one

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › drop › removes the top value on the stack if it is not the only one

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › drop › errors if there is nothing on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › swap › swaps the top two values on the stack if they are the only ones

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › swap › swaps the top two values on the stack if they are not the only ones

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › swap › errors if there is nothing on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › swap › errors if there is only one value on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › over › copies the second element if there are only two

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › over › copies the second element if there are more than two

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › over › errors if there is nothing on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › over › errors if there is only one value on the stack

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › can consist of built-in words

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › execute in the right order

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › can override other user-defined words

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › can override built-in words

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › can override built-in operators

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › can use different words with the same name

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › can define word that uses word with the same name

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › cannot redefine numbers

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › cannot redefine negative numbers

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › errors if executing a non-existent word

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › user-defined words › only defines locally

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › case-insensitivity › DUP is case-insensitive

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › case-insensitivity › DROP is case-insensitive

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › case-insensitivity › SWAP is case-insensitive

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › case-insensitivity › OVER is case-insensitive

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › case-insensitivity › user-defined words are case-insensitive

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

  ● Forth › case-insensitivity › definitions are case-insensitive

    TypeError: Cannot set property stack of #<Forth> which has only a getter

       6 | export class Forth {
       7 |   constructor() {
    >  8 |     this.stack = [];
         |               ^
       9 |   }
      10 |
      11 |   evaluate(input) {

      at new Forth (forth.js:8:15)
      at Object.<anonymous> (forth.spec.js:7:13)

Test Suites: 1 failed, 1 total
Tests:       49 failed, 49 total
Snapshots:   0 total
Time:        0.774 s, estimated 2 s
Ran all test suites matching /.\/LICENSE|.\/babel.config.js|.\/forth.js|.\/forth.spec.js|.\/node_modules|.\/package-lock.json|.\/package.json/i.

```