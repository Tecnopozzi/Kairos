from json import dumps


class Tree:
    def __init__(self, label, children=None):
        self.label = label
        self.children = children if children is not None else []

    def __dict__(self):
        return {self.label: [c.__dict__() for c in sorted(self.children)]}

    def __str__(self, indent=None):
        return dumps(self.__dict__(), indent=indent)

    def __lt__(self, other):
        return self.label < other.label

    def __eq__(self, other):
        return self.__dict__() == other.__dict__()

    def _find_path_to_node(self, target_label, current_path=None):
        """
        Helper method to find the path from the root to a node with target_label.
        Returns the path as a list of Tree nodes if found, None otherwise.
        """
        if current_path is None:
            current_path = []
        
        current_path = current_path + [self]
        
        if self.label == target_label:
            return current_path
        
        for child in self.children:
            path = child._find_path_to_node(target_label, current_path)
            if path is not None:
                return path
                
        return None

    def from_pov(self, from_node):
        # Find the path from the current root to the node with 'from_node' label
        path = self._find_path_to_node(from_node)
        
        if path is None:
            raise ValueError("Tree could not be reoriented")
        
        # Reconstruct the tree by reversing edges along the path
        # The path includes the root and the target node
        # We need to create a new tree structure where the target is the root
        
        # Path is [n0, n1, ..., nk] where n0 is old root, nk is target.
        # New root is nk.
        # nk's children are:
        #   - nk's original children (excluding n(k-1))
        #   - n(k-1) (with its own children adjusted)
        # n(k-1)'s children in new tree are:
        #   - n(k-1)'s original children (excluding n(k-2))
        #   - n(k-2) (with its own children adjusted)
        # ...
        # n1's children in new tree are:
        #   - n1's original children (excluding n0)
        #   - n0 (with its own children adjusted)
        # n0's children in new tree are:
        #   - n0's original children (excluding n1)
        
        # We can implement this by creating new Tree nodes.
        
        def build_subtree(node, next_node_in_path):
            """
            Builds a subtree rooted at 'node'.
            'next_node_in_path' is the node in the original tree that was the parent of 'node'
            in the path from old root to target. In the new tree, this 'next_node_in_path'
            will be a child of 'node'.
            """
            new_children = []
            
            # Add original children except 'next_node_in_path'
            for child in node.children:
                if child is not next_node_in_path:
                    new_children.append(build_subtree(child, node))
            
            # Add 'next_node_in_path' as a child
            if next_node_in_path is not None:
                new_children.append(build_subtree(next_node_in_path, node))
                
            return Tree(node.label, new_children)

        # Start building from the target node (nk)
        # The node towards the old root is n(k-1)
        if len(path) > 1:
            parent_in_path = path[-2]
        else:
            parent_in_path = None
            
        new_root = build_subtree(path[-1], parent_in_path)
        return new_root

    def path_to(self, from_node, to_node):
        # Reorient the tree from from_node
        new_tree = self.from_pov(from_node)
        
        # Find path from new root (from_node) to to_node
        # BFS or DFS from new_tree to to_node
        from collections import deque
        
        queue = deque([(new_tree, [new_tree])])
        visited = set()
        
        while queue:
            current, path = queue.popleft()
            
            if current.label == to_node:
                return path
            
            for child in current.children:
                if child not in visited:
                    visited.add(child)
                    queue.append((child, path + [child]))
                    
        raise ValueError("Path not found")
