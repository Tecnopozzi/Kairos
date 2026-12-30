//
// This is only a SKELETON file for the 'List Ops' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class List {
  constructor(items = []) {
    this._list = items;
  }

  append(list) {
    let i = 0;
    const items = list._list;
    while (i < items.length) {
      this._list[this._list.length] = items[i];
      i++;
    }
    return this;
  }

  concat(list) {
    const result = new List();
    let i = 0;
    const items = this._list;
    while (i < items.length) {
      result._list[result._list.length] = items[i];
      i++;
    }

    i = 0;
    const lists = list._list;
    while (i < lists.length) {
      let j = 0;
      const subList = lists[i];
      const subItems = subList._list;
      while (j < subItems.length) {
        result._list[result._list.length] = subItems[j];
        j++;
      }
      i++;
    }
    return result;
  }

  filter(predicate) {
    const result = new List();
    let i = 0;
    const items = this._list;
    while (i < items.length) {
      if (predicate(items[i])) {
        result._list[result._list.length] = items[i];
      }
      i++;
    }
    return result;
  }

  map(transform) {
    const result = new List();
    let i = 0;
    const items = this._list;
    while (i < items.length) {
      result._list[result._list.length] = transform(items[i]);
      i++;
    }
    return result;
  }

  length() {
    let count = 0;
    let i = 0;
    const items = this._list;
    while (i < items.length) {
      count++;
      i++;
    }
    return count;
  }

  foldl(fn, initial) {
    let acc = initial;
    let i = 0;
    const items = this._list;
    while (i < items.length) {
      acc = fn(acc, items[i]);
      i++;
    }
    return acc;
  }

  foldr(fn, initial) {
    let acc = initial;
    let i = this._list.length - 1;
    while (i >= 0) {
      acc = fn(acc, this._list[i]);
      i--;
    }
    return acc;
  }

  reverse() {
    const result = new List();
    let i = this._list.length - 1;
    while (i >= 0) {
      result._list[result._list.length] = this._list[i];
      i--;
    }
    return result;
  }
}
