package pov

import (
	"errors"
)

type Tree struct {
	val      string
	children []*Tree
}

// New creates and returns a new Tree with the given root value and children.
func New(value string, children ...*Tree) *Tree {
	return &Tree{
		val:      value,
		children: children,
	}
}

// Value returns the value at the root of a tree.
func (tr *Tree) Value() string {
	if tr == nil {
		panic("nil tree")
	}
	return tr.val
}

// Children returns a slice containing the children of a tree.
// There is no need to sort the elements in the result slice,
// they can be in any order.
func (tr *Tree) Children() []*Tree {
	if tr == nil {
		return nil
	}
	return tr.children
}

// String describes a tree in a compact S-expression format.
// This helps to make test outputs more readable.
// Feel free to adapt this method as you see fit.
func (tr *Tree) String() string {
	if tr == nil {
		return "nil"
	}
	result := tr.val
	if len(tr.children) == 0 {
		return result
	}
	for _, ch := range tr.children {
		result += " " + ch.String()
	}
	return "(" + result + ")"
}

// POV problem-specific functions

// FromPov returns the pov from the node specified in the argument.
func (tr *Tree) FromPov(from string) *Tree {
	if tr == nil {
		return nil
	}
	
	// Find the path from root to 'from' to ensure 'from' exists.
	path := tr.PathTo(tr.val, from)
	if path == nil {
		return nil
	}
	
	newRoot := rebuildPov(tr, from, nil)
	if newRoot == nil {
		return nil
	}
	return newRoot
}

// Helper to find the node and rebuild the tree structure.
// parent is the parent of the current node 'tr' in the original tree.
func rebuildPov(tr *Tree, from string, parent *Tree) *Tree {
	if tr == nil {
		return nil
	}
	if tr.val == from {
		// Found the target node.
		// The new children of this node will be:
		// 1. The parent (if any)
		// 2. The original children of this node
		var newChildren []*Tree
		if parent != nil {
			newChildren = append(newChildren, parent)
		}
		for _, child := range tr.children {
			newChildren = append(newChildren, child)
		}
		return &Tree{
			val:      tr.val,
			children: newChildren,
		}
	}
	
	// Search in children
	for _, child := range tr.children {
		// We need to pass the current node 'tr' as the parent for the child
		result := rebuildPov(child, from, tr)
		if result != nil {
			// Found the node in the subtree.
			// Construct the new 'tr' node.
			// Its children will be:
			// - The parent of 'tr' (if any)
			// - All children of 'tr' EXCEPT 'child'
			
			var newChildren []*Tree
			if parent != nil {
				newChildren = append(newChildren, parent)
			}
			for _, gc := range tr.children {
				if gc != child {
					newChildren = append(newChildren, gc)
				}
			}
			newTr := &Tree{
				val:      tr.val,
				children: newChildren,
			}
			
			// Attach newTr to the node in result that corresponds to child
			addChildToNode(result, child.val, newTr)
			return result
		}
	}
	return nil
}

func addChildToNode(root *Tree, value string, child *Tree) {
	if root == nil {
		return
	}
	if root.val == value {
		root.children = append(root.children, child)
		return
	}
	for _, c := range root.children {
		addChildToNode(c, value, child)
	}
}

// PathTo returns the shortest path between two nodes in the tree.
func (tr *Tree) PathTo(from, to string) []string {
	if tr == nil {
		return nil
	}
	
	// Helper to find path from root to target
	var findPath func(t *Tree, target string, currentPath []string) []string
	findPath = func(t *Tree, target string, currentPath []string) []string {
		if t == nil {
			return nil
		}
		path := append(currentPath, t.val)
		if t.val == target {
			return path
		}
		for _, child := range t.children {
			result := findPath(child, target, path)
			if result != nil {
				return result
			}
		}
		return nil
	}
	
	pathFrom := findPath(tr, from, nil)
	if pathFrom == nil {
		return nil
	}
	
	pathTo := findPath(tr, to, nil)
	if pathTo == nil {
		return nil
	}
	
	// Find common prefix length
	i := 0
	for i < len(pathFrom) && i < len(pathTo) {
		if pathFrom[i] == pathTo[i] {
			i++
		} else {
			break
		}
	}
	
	// Construct result
	// Reverse pathFrom[i-1:]
	result := make([]string, 0, len(pathFrom)-i + len(pathTo)-i + 1)
	
	// Add reverse of pathFrom[i-1:]
	for j := len(pathFrom) - 1; j >= i-1; j-- {
		result = append(result, pathFrom[j])
	}
	
	// Add pathTo[i:]
	for j := i; j < len(pathTo); j++ {
		result = append(result, pathTo[j])
	}
	
	return result
}
