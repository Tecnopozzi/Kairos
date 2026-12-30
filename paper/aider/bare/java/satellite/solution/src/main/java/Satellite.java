import java.util.List;
import java.util.HashMap;
import java.util.Map;

public class Satellite {
    
    static class Node {
        char value;
        Node left;
        Node right;

        Node(char value, Node left, Node right) {
            this.value = value;
            this.left = left;
            this.right = right;
        }
    }

    public Tree treeFromTraversals(List<Character> preorderInput, List<Character> inorderInput) {
        if (preorderInput.size() != inorderInput.size()) {
            throw new IllegalArgumentException("Traversals must have the same length");
        }
        
        int n = preorderInput.size();
        if (n == 0) {
            return new Tree(null);
        }
        
        // Check for duplicates
        if (preorderInput.size() != preorderInput.stream().distinct().count() ||
            inorderInput.size() != inorderInput.stream().distinct().count()) {
            throw new IllegalArgumentException("Traversals must not contain duplicates");
        }
        
        // Check if both contain the same elements
        if (!preorderInput.containsAll(inorderInput) || !inorderInput.containsAll(preorderInput)) {
            throw new IllegalArgumentException("Traversals must contain the same elements");
        }

        Map<Character, Integer> inorderIndexMap = new HashMap<>();
        for (int i = 0; i < inorderInput.size(); i++) {
            inorderIndexMap.put(inorderInput.get(i), i);
        }

        Node root = buildTree(preorderInput, 0, preorderInput.size() - 1, 
                              inorderInput, 0, inorderInput.size() - 1, 
                              inorderIndexMap);
        
        return new Tree(root);
    }
    
    private Node buildTree(List<Character> preorder, int preStart, int preEnd,
                           List<Character> inorder, int inStart, int inEnd,
                           Map<Character, Integer> inorderIndexMap) {
        if (preStart > preEnd || inStart > inEnd) {
            return null;
        }
        
        char rootValue = preorder.get(preStart);
        
        int inIndex = inorderIndexMap.get(rootValue);
        int leftSize = inIndex - inStart;
        
        Node left = buildTree(preorder, preStart + 1, preStart + leftSize,
                              inorder, inStart, inIndex - 1,
                              inorderIndexMap);
        
        Node right = buildTree(preorder, preStart + leftSize + 1, preEnd,
                               inorder, inIndex + 1, inEnd,
                               inorderIndexMap);
        
        return new Node(rootValue, left, right);
    }
}
