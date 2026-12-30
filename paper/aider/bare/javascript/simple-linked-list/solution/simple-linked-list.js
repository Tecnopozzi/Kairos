//
// This is only a SKELETON file for the 'Simple Linked List' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class Element {
  constructor(value, next = null) {
    this._value = value;
    this._next = next;
  }

  get value() {
    return this._value;
  }

  get next() {
    return this._next;
  }
}

export class List {
  constructor(values = []) {
    this._head = null;
    if (Array.isArray(values)) {
      values.forEach((value) => this.add(value));
    }
  }

  add(value) {
    let element;
    if (value instanceof Element) {
      element = value;
    } else {
      element = new Element(value, this._head);
    }
    this._head = element;
  }

  get length() {
    let count = 0;
    let current = this._head;
    while (current) {
      count++;
      current = current.next;
    }
    return count;
  }

  get head() {
    return this._head;
  }

  toArray() {
    const result = [];
    let current = this._head;
    while (current) {
      result.push(current.value);
      current = current.next;
    }
    return result;
  }

  reverse() {
    const newList = new List();
    let current = this._head;
    while (current) {
      newList.add(current.value);
      current = current.next;
    }
    return newList;
  }
}
