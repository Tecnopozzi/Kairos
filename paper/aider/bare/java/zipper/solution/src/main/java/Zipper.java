import java.util.Objects;

class Zipper {
    private final int val;
    private final Zipper left;
    private final Zipper right;
    private final Zipper up;

    Zipper(int val) {
        this.val = val;
        this.left = null;
        this.right = null;
        this.up = null;
    }

    private Zipper(int val, Zipper left, Zipper right, Zipper up) {
        this.val = val;
        this.left = left;
        this.right = right;
        this.up = up;
    }

    BinaryTree toTree() {
        if (up == null) {
            return new BinaryTree(this);
        }
        Zipper current = this;
        while (current.up != null) {
            Zipper parent = current.up;
            if (parent.left == current) {
                current = new Zipper(parent.val, current, parent.right, parent.up);
            } else {
                current = new Zipper(parent.val, parent.left, current, parent.up);
            }
        }
        return new BinaryTree(current);
    }

    int getValue() {
        return val;
    }

    Zipper setLeft(Zipper leftChild) {
        return new Zipper(val, leftChild, right, up);
    }

    Zipper setRight(Zipper rightChild) {
        return new Zipper(val, left, rightChild, up);
    }

    Zipper setValue(int val) {
        return new Zipper(val, left, right, up);
    }

    Zipper getLeft() {
        return left;
    }

    Zipper getRight() {
        return right;
    }

    int getVal() {
        return val;
    }

    @Override
    public boolean equals(Object o) {
        if (this == o) return true;
        if (o == null || getClass() != o.getClass()) return false;
        Zipper zipper = (Zipper) o;
        return val == zipper.val &&
               Objects.equals(left, zipper.left) &&
               Objects.equals(right, zipper.right) &&
               Objects.equals(up, zipper.up);
    }

    @Override
    public int hashCode() {
        return Objects.hash(val, left, right, up);
    }
}

class BinaryTree {
    private final Zipper root;

    BinaryTree(int value) {
        this.root = new Zipper(value);
    }

    BinaryTree(Zipper root) {
        this.root = root;
    }

    Zipper getRoot() {
        return root;
    }

    String printTree() {
        return printNode(root);
    }

    private String printNode(Zipper z) {
        if (z == null) {
            return "";
        }
        
        String leftStr = "";
        if (z.getLeft() != null) {
            leftStr = printNode(z.getLeft()) + " -> ";
        }
        
        String rightStr = "";
        if (z.getRight() != null) {
            rightStr = " <- " + printNode(z.getRight());
        }
        
        return leftStr + z.getVal() + rightStr;
    }
}
