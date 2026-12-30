import java.util.*;

class Tree {
    private final String label;
    private final List<Tree> children;

    public Tree(String label) {
        this(label, new ArrayList<>());
    }

    public Tree(String label, List<Tree> children) {
        this.label = label;
        this.children = children;
    }

    public static Tree of(String label) {
        return new Tree(label);
    }

    public static Tree of(String label, List<Tree> children) {
        return new Tree(label, children);
    }

    @Override
    public boolean equals(Object o) {
        if (this == o) return true;
        if (o == null || getClass() != o.getClass()) return false;
        Tree tree = (Tree) o;
        return label.equals(tree.label)
                && children.size() == tree.children.size()
                && children.containsAll(tree.children)
                && tree.children.containsAll(children);
    }

    @Override
    public int hashCode() {
        return Objects.hash(label, children);
    }

    @Override
    public String toString() {
        return "Tree{" + label +
                ", " + children +
                "}";
    }

    public Tree fromPov(String fromNode) {
        List<Tree> path = findPath(this, fromNode);
        if (path == null) {
            throw new UnsupportedOperationException("Tree could not be reoriented");
        }

        // Reorient the tree by creating a new tree structure
        // The path is from root to fromNode.
        // We need to reverse the edges along this path.
        
        // Helper to reorient a subtree
        return reorient(path, 0);
    }

    private Tree reorient(List<Tree> path, int index) {
        if (index >= path.size()) {
            return null;
        }

        Tree currentNode = path.get(index);
        
        // Create a new node for the current position in the reoriented tree
        List<Tree> newChildren = new ArrayList<>();
        
        // Add the next node in the path as the first child
        if (index + 1 < path.size()) {
            Tree nextNode = path.get(index + 1);
            // Recursively reorient the next node
            // The next node's children should include the current node (as a child)
            // and all its other children (except the one leading to the current node in the original tree)
            
            // But wait, the standard recursive approach is simpler:
            // For the node at 'index', its children in the new tree are:
            // 1. The result of reorienting the next node in the path
            // 2. All children of the current node EXCEPT the next node in the path
            
            Tree reorientedNext = reorient(path, index + 1);
            if (reorientedNext != null) {
                newChildren.add(reorientedNext);
            }
            
            for (Tree child : currentNode.children) {
                if (!child.equals(nextNode)) {
                    newChildren.add(child);
                }
            }
        } else {
            // Leaf in the path (the target node)
            // Its children are all its original children
            for (Tree child : currentNode.children) {
                newChildren.add(child);
            }
        }
        
        return new Tree(currentNode.label, newChildren);
    }

    public List<String> pathTo(String fromNode, String toNode) {
        List<Tree> pathFrom = findPath(this, fromNode);
        if (pathFrom == null) {
            throw new UnsupportedOperationException("No path found");
        }
        
        List<Tree> pathTo = findPath(this, toNode);
        if (pathTo == null) {
            throw new UnsupportedOperationException("No path found");
        }

        // Find LCA
        int lcaIndex = 0;
        while (lcaIndex < pathFrom.size() && lcaIndex < pathTo.size()) {
            if (pathFrom.get(lcaIndex).equals(pathTo.get(lcaIndex))) {
                lcaIndex++;
            } else {
                break;
            }
        }
        
        List<String> result = new ArrayList<>();
        
        // LCA is at index lcaIndex - 1
        // Path from fromNode to LCA (reverse of pathFrom up to LCA)
        for (int i = pathFrom.size() - 1; i >= lcaIndex - 1; i--) {
            result.add(pathFrom.get(i).label);
        }
        
        // Path from LCA to toNode (skip LCA as it's already added)
        // LCA is at lcaIndex - 1, so start from lcaIndex
        for (int i = lcaIndex; i < pathTo.size(); i++) {
            result.add(pathTo.get(i).label);
        }
        
        return result;
    }
    
    private List<Tree> findPath(Tree root, String target) {
        if (root.label.equals(target)) {
            List<Tree> path = new ArrayList<>();
            path.add(root);
            return path;
        }
        
        for (Tree child : root.children) {
            List<Tree> path = findPath(child, target);
            if (path != null) {
                path.add(0, root);
                return path;
            }
        }
        
        return null;
    }
}
