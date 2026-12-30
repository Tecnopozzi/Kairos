//
// This is only a SKELETON file for the 'React' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class InputCell {
  constructor(value) {
    this._value = value;
    this._dependents = new Set();
  }

  get value() {
    return this._value;
  }

  setValue(value) {
    if (this._value !== value) {
      this._value = value;
      this._dependents.forEach((dep) => dep.changed());
    }
  }

  addDependent(dependent) {
    this._dependents.add(dependent);
  }
}

export class ComputeCell {
  constructor(inputCells, fn) {
    this._inputCells = inputCells;
    this._fn = fn;
    this._value = this._computeValue();
    this._callbacks = new Set();
    this._dependents = new Set();
    
    inputCells.forEach((cell) => {
      cell.addDependent(this);
    });
  }

  get value() {
    return this._value;
  }

  addCallback(cb) {
    this._callbacks.add(cb);
  }

  removeCallback(cb) {
    this._callbacks.delete(cb);
  }

  _computeValue() {
    return this._fn(this._inputCells.map((cell) => cell.value));
  }

  changed() {
    const newValue = this._computeValue();
    if (this._value !== newValue) {
      this._value = newValue;
      this._dependents.forEach((dep) => dep.changed());
      
      this._callbacks.forEach((cb) => {
        cb({ value: this._value });
      });
    }
  }

  addDependent(dependent) {
    this._dependents.add(dependent);
  }
}

export class CallbackCell {
  constructor(fn) {
    this._fn = fn;
    this._lastArg = null;
  }

  get value() {
    return this._lastArg ? this._lastArg.value : undefined;
  }

  get lastCallbackArg() {
    return this._lastArg;
  }

  call(arg) {
    this._lastArg = arg;
    return this._fn(arg);
  }
}
