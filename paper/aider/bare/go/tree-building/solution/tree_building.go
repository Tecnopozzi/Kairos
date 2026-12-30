package tree

import (
	"errors"
	"sort"
)

type Record struct {
	ID     int
	Parent int
	// feel free to add fields as you see fit
}

type Node struct {
	ID       int
	Children []*Node
	// feel free to add fields as you see fit
}

func Build(records []Record) (*Node, error) {
	if len(records) == 0 {
		return nil, nil
	}

	n := len(records)
	nodes := make([]*Node, n)
	for i := range nodes {
		nodes[i] = &Node{ID: i}
	}

	seen := make([]bool, n)

	for _, r := range records {
		if r.ID < 0 || r.ID >= n {
			return nil, errors.New("record ID out of range")
		}
		if seen[r.ID] {
			return nil, errors.New("duplicate record ID")
		}
		seen[r.ID] = true

		if r.ID == 0 {
			if r.Parent != 0 {
				return nil, errors.New("root node has non-zero parent")
			}
			continue
		}

		if r.Parent >= r.ID {
			return nil, errors.New("parent ID greater than or equal to child ID")
		}
		
		parent := nodes[r.Parent]
		parent.Children = append(parent.Children, nodes[r.ID])
	}

	// Check if all IDs were present
	for _, s := range seen {
		if !s {
			return nil, errors.New("missing record ID")
		}
	}

	// Sort children by ID for consistent output
	var sortNodes func(*Node)
	sortNodes = func(node *Node) {
		sort.Slice(node.Children, func(i, j int) bool {
			return node.Children[i].ID < node.Children[j].ID
		})
		for _, child := range node.Children {
			sortNodes(child)
		}
	}

	sortNodes(nodes[0])

	return nodes[0], nil
}
