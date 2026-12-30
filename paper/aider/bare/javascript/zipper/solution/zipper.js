//
// This is only a SKELETON file for the 'Zipper' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class Zipper {
  constructor(tree, focus) {
    this.tree = tree;
    this.focus = focus;
  }

  static fromTree(tree) {
    return new Zipper(tree, tree);
  }

  toTree() {
    return this.tree;
  }

  value() {
    return this.focus.value;
  }

  left() {
    if (!this.focus.left) {
      return null;
    }
    return new Zipper(this.tree, this.focus.left);
  }

  right() {
    if (!this.focus.right) {
      return null;
    }
    return new Zipper(this.tree, this.focus.right);
  }

  up() {
    const parent = this._findParent(this.tree, this.focus);
    if (!parent) {
      return null;
    }
    return new Zipper(this.tree, parent);
  }

  setValue(newValue) {
    const newTree = this._updateValue(this.tree, this.focus, newValue);
    return new Zipper(newTree, newTree);
  }

  setLeft(newLeft) {
    const newTree = this._updateLeft(this.tree, this.focus, newLeft);
    return new Zipper(newTree, newTree);
  }

  setRight(newRight) {
    const newTree = this._updateRight(this.tree, this.focus, newRight);
    return new Zipper(newTree, newTree);
  }

  _findParent(tree, target) {
    if (!tree) {
      return null;
    }
    if (tree.left === target || tree.right === target) {
      return tree;
    }
    const leftParent = this._findParent(tree.left, target);
    if (leftParent) {
      return leftParent;
    }
    return this._findParent(tree.right, target);
  }

  _updateValue(tree, target, newValue) {
    if (!tree) {
      return null;
    }
    if (tree === target) {
      return { ...tree, value: newValue };
    }
    const newLeft = this._updateValue(tree.left, target, newValue);
    if (newLeft !== tree.left) {
      return { ...tree, left: newLeft };
    }
    const newRight = this._updateValue(tree.right, target, newValue);
    if (newRight !== tree.right) {
      return { ...tree, right: newRight };
    }
    return tree;
  }

  _updateLeft(tree, target, newLeft) {
    if (!tree) {
      return null;
    }
    if (tree === target) {
      return { ...tree, left: newLeft };
    }
    const newLeftSub = this._updateLeft(tree.left, target, newLeft);
    if (newLeftSub !== tree.left) {
      return { ...tree, left: newLeftSub };
    }
    const newRightSub = this._updateLeft(tree.right, target, newLeft);
    if (newRightSub !== tree.right) {
      return { ...tree, right: newRightSub };
    }
    return tree;
  }

  _updateRight(tree, target, newRight) {
    if (!tree) {
      return null;
    }
    if (tree === target) {
      return { ...tree, right: newRight };
    }
    const newLeftSub = this._updateRight(tree.left, target, newRight);
    if (newLeftSub !== tree.left) {
      return { ...tree, left: newLeftSub };
    }
    const newRightSub = this._updateRight(tree.right, target, newRight);
    if (newRightSub !== tree.right) {
      return { ...tree, right: newRightSub };
    }
    return tree;
  }
}
