// This is only a SKELETON file for the 'Robot Name' exercise. It's been
// provided as a convenience to get your started writing code faster.

export class Robot {
  constructor() {
    this._name = null;
  }

  get name() {
    if (!this._name) {
      this._name = Robot.generateUniqueName();
    }
    return this._name;
  }

  reset() {
    this._name = null;
  }
}

const usedNames = new Set();

Robot.releaseNames = () => {
  usedNames.clear();
};

function generateRandomChar(chars) {
  return chars[Math.floor(Math.random() * chars.length)];
}

function generateUniqueName() {
  let name;
  do {
    const letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';
    const digits = '0123456789';
    
    const letter1 = generateRandomChar(letters);
    const letter2 = generateRandomChar(letters);
    const digit1 = generateRandomChar(digits);
    const digit2 = generateRandomChar(digits);
    const digit3 = generateRandomChar(digits);
    
    name = `${letter1}${letter2}${digit1}${digit2}${digit3}`;
  } while (usedNames.has(name));
  
  usedNames.add(name);
  return name;
}

Robot.generateUniqueName = generateUniqueName;
