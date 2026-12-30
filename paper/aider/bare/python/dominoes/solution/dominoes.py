def can_chain(dominoes):
    if not dominoes:
        return []

    # Check if a valid chain exists using backtracking
    # We need to use all dominoes exactly once.
    
    # Helper to check if graph is connected (ignoring isolated vertices with degree 0, 
    # but here all dominoes must be used, so if we can't form a single chain, it's invalid).
    # Actually, the problem implies we must use ALL dominoes.
    # If the graph of dominoes is disconnected (e.g., two separate loops), we can't form a single chain using all dominoes.
    
    # First, check degrees. In a valid Eulerian circuit (which a domino chain is), 
    # every vertex must have an even degree.
    from collections import defaultdict, Counter
    
    degree = defaultdict(int)
    for d in dominoes:
        degree[d[0]] += 1
        degree[d[1]] += 1
        
    for v in degree:
        if degree[v] % 2 != 0:
            return None

    # Check connectivity. All dominoes must belong to the same connected component.
    # We can use Union-Find or BFS/DFS on the graph where nodes are numbers and edges are dominoes.
    # Since we need to use all dominoes, the graph formed by the dominoes must be connected.
    
    # Build adjacency list for connectivity check
    adj = defaultdict(set)
    for d in dominoes:
        adj[d[0]].add(d[1])
        adj[d[1]].add(d[0])
        
    if not adj:
        return []
        
    start_node = dominoes[0][0]
    visited = set()
    stack = [start_node]
    while stack:
        node = stack.pop()
        if node not in visited:
            visited.add(node)
            for neighbor in adj[node]:
                if neighbor not in visited:
                    stack.append(neighbor)
                    
    # Check if all nodes involved in dominoes are visited
    all_nodes = set()
    for d in dominoes:
        all_nodes.add(d[0])
        all_nodes.add(d[1])
        
    if visited != all_nodes:
        return None

    # Now perform backtracking to find the chain
    # Since we established connectivity and even degrees, an Eulerian circuit exists.
    # We just need to find one.
    
    # Use Hierholzer's algorithm or simple backtracking. 
    # Given the constraints and potential for multiple identical dominoes, 
    # backtracking with a used-list is safer for small N.
    
    # Sort dominoes to make deterministic? Not strictly necessary but helps debugging.
    # We'll work with indices to handle duplicates correctly.
    
    n = len(dominoes)
    used = [False] * n
    
    # Start with the first domino. We can try both orientations if needed, 
    # but since it's a cycle, fixing the first domino's orientation relative to the start 
    # is sufficient if we allow flipping subsequent ones.
    # However, the first domino in the output chain can be any domino.
    # Let's fix the first domino in the chain to be dominoes[0] in its original orientation.
    # If a solution exists, it can be rotated to start with this domino.
    # But wait, dominoes[0] might need to be flipped to fit into the chain starting at its '1' side?
    # No, the chain is a cycle. We can start anywhere.
    # Let's just try to build a chain starting with dominoes[0] as [a, b].
    
    chain = [dominoes[0]]
    used[0] = True
    
    def solve(current_chain, current_used):
        if len(current_chain) == n:
            # Check if the last matches the first
            if current_chain[0][0] == current_chain[-1][1]:
                return current_chain
            return None
            
        last_val = current_chain[-1][1]
        
        for i in range(n):
            if not current_used[i]:
                d = dominoes[i]
                # Try normal orientation
                if d[0] == last_val:
                    current_used[i] = True
                    current_chain.append(d)
                    res = solve(current_chain, current_used)
                    if res:
                        return res
                    current_chain.pop()
                    current_used[i] = False
                    
                # Try flipped orientation
                if d[1] == last_val:
                    # If d[0] == d[1], it's the same, already tried above? 
                    # If d[0] == last_val and d[1] == last_val, both branches are identical.
                    # But we need to be careful not to double count if d[0]==d[1].
                    if d[0] == d[1]:
                        continue
                        
                    flipped_d = (d[1], d[0])
                    current_used[i] = True
                    current_chain.append(flipped_d)
                    res = solve(current_chain, current_used)
                    if res:
                        return res
                    current_chain.pop()
                    current_used[i] = False
                    
        return None

    result = solve(chain, used)
    
    if result:
        return result
    else:
        return None
