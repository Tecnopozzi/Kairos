package react

// Define reactor, cell and canceler types here.
// These types will implement the Reactor, Cell and Canceler interfaces, respectively.

type reactor struct {
	cells []*cell
}

type cell struct {
	value       int
	reactor     *reactor
	deps        []*cell
	dependents  []*cell
	compute1    func(int) int
	compute2    func(int, int) int
	callbacks   []callbackEntry
	isInput     bool
	nextCallbackID int
}

type callbackEntry struct {
	id   int
	fn   func(int)
}

type canceler struct {
	cell *cell
	id   int
}

func (c *canceler) Cancel() {
	if c.cell == nil {
		return
	}
	for i, entry := range c.cell.callbacks {
		if entry.id == c.id {
			c.cell.callbacks = append(c.cell.callbacks[:i], c.cell.callbacks[i+1:]...)
			break
		}
	}
}

func (c *cell) Value() int {
	return c.value
}

func (c *cell) SetValue(value int) {
	if c.isInput {
		if c.value == value {
			return
		}
		c.value = value
		c.reactor.propagate(c)
	}
}

func (c *cell) AddCallback(callback func(int)) Canceler {
	id := c.nextCallbackID
	c.nextCallbackID++
	entry := callbackEntry{
		id:   id,
		fn:   callback,
	}
	c.callbacks = append(c.callbacks, entry)
	return &canceler{
		cell: c,
		id:   id,
	}
}

func New() Reactor {
	return &reactor{
		cells: make([]*cell, 0),
	}
}

func (r *reactor) CreateInput(initial int) InputCell {
	c := &cell{
		value:   initial,
		reactor: r,
		isInput: true,
	}
	r.cells = append(r.cells, c)
	return c
}

func (r *reactor) CreateCompute1(dep Cell, compute func(int) int) ComputeCell {
	depCell := dep.(*cell)
	c := &cell{
		reactor:    r,
		deps:       []*cell{depCell},
		compute1:   compute,
		isInput:    false,
	}
	
	// Add c as a dependent of depCell
	depCell.dependents = append(depCell.dependents, c)
	
	c.value = compute(depCell.value)
	r.cells = append(r.cells, c)
	
	return c
}

func (r *reactor) CreateCompute2(dep1, dep2 Cell, compute func(int, int) int) ComputeCell {
	dep1Cell := dep1.(*cell)
	dep2Cell := dep2.(*cell)
	
	c := &cell{
		reactor:    r,
		deps:       []*cell{dep1Cell, dep2Cell},
		compute2:   compute,
		isInput:    false,
	}
	
	// Add c as a dependent of dep1 and dep2
	dep1Cell.dependents = append(dep1Cell.dependents, c)
	dep2Cell.dependents = append(dep2Cell.dependents, c)
	
	c.value = compute(dep1Cell.value, dep2Cell.value)
	r.cells = append(r.cells, c)
	
	return c
}

func (r *reactor) propagate(start *cell) {
	// 1. Identify all affected cells using BFS starting from the changed cell.
	// We need to traverse through dependents.
	affected := make(map[*cell]bool)
	queue := []*cell{start}
	affected[start] = true
	
	for len(queue) > 0 {
		current := queue[0]
		queue = queue[1:]
		
		for _, dep := range current.dependents {
			if !affected[dep] {
				affected[dep] = true
				queue = append(queue, dep)
			}
		}
	}
	
	// 2. Compute new values for all affected cells in topological order.
	// Since we have dependents, we can just do a BFS/DFS again or use Kahn's algorithm.
	// However, since the graph is a DAG (no cycles in valid reactive systems), 
	// and we want to update dependencies before dependents, we can use a simple recursive update 
	// or iterative topological sort. Given the potential depth, iterative topological sort is safer.
	
	// Calculate in-degrees within the affected subgraph
	inDegree := make(map[*cell]int)
	for cell := range affected {
		inDegree[cell] = 0
	}
	
	// Build adjacency list for topo sort: Edge from Dependency -> Dependent
	// If B depends on A, then A must be processed before B.
	adj := make(map[*cell][]*cell)
	for cell := range affected {
		for _, dep := range cell.deps {
			if affected[dep] {
				adj[dep] = append(adj[dep], cell)
				inDegree[cell]++
			}
		}
	}
	
	// Find starting nodes (in-degree 0)
	var stack []*cell
	for cell, deg := range inDegree {
		if deg == 0 {
			stack = append(stack, cell)
		}
	}
	
	var sorted []*cell
	for len(stack) > 0 {
		current := stack[len(stack)-1]
		stack = stack[:len(stack)-1]
		sorted = append(sorted, current)
		
		for _, next := range adj[current] {
			inDegree[next]--
			if inDegree[next] == 0 {
				stack = append(stack, next)
			}
		}
	}
	
	// 3. Update values and track changes
	// We must update values in topological order so that when we compute a cell,
	// its dependencies are already up-to-date.
	
	// Store old values to determine if callbacks need to fire
	oldValues := make(map[*cell]int)
	for cell := range affected {
		oldValues[cell] = cell.value
	}
	
	// Update values
	for _, c := range sorted {
		if c.isInput {
			continue
		}
		
		var newValue int
		if c.compute1 != nil {
			newValue = c.compute1(c.deps[0].value)
		} else if c.compute2 != nil {
			newValue = c.compute2(c.deps[0].value, c.deps[1].value)
		}
		
		c.value = newValue
	}
	
	// 4. Trigger callbacks for cells whose value changed
	for _, c := range sorted {
		if c.value != oldValues[c] {
			for _, entry := range c.callbacks {
				entry.fn(c.value)
			}
		}
	}
}
