from collections import deque
import math

def measure(bucket_one, bucket_two, goal, start_bucket):
    if goal > max(bucket_one, bucket_two):
        raise ValueError("Goal is larger than either bucket.")
    
    # Check if goal is achievable (GCD check)
    if goal % math.gcd(bucket_one, bucket_two) != 0:
        raise ValueError("Goal cannot be reached with given bucket sizes.")

    # State: (amount_in_bucket_one, amount_in_bucket_two)
    
    # Initial state depends on start_bucket
    if start_bucket == 'one':
        initial_state = (bucket_one, 0)
    elif start_bucket == 'two':
        initial_state = (0, bucket_two)
    else:
        raise ValueError("Invalid start bucket.")

    # Forbidden state: starting bucket empty, other full
    if start_bucket == 'one':
        forbidden_state = (0, bucket_two)
    else:
        forbidden_state = (bucket_one, 0)

    # BFS
    queue = deque([(initial_state, 1)]) # (state, steps)
    visited = {initial_state}

    # Check if initial state is the goal
    if initial_state[0] == goal:
        return (1, 'one', initial_state[1])
    if initial_state[1] == goal:
        return (1, 'two', initial_state[0])

    while queue:
        current_state, steps = queue.popleft()
        b1, b2 = current_state

        # Generate next possible states
        next_states = []
        
        # 1. Fill bucket one
        next_states.append((bucket_one, b2))
        # 2. Fill bucket two
        next_states.append((b1, bucket_two))
        # 3. Empty bucket one
        next_states.append((0, b2))
        # 4. Empty bucket two
        next_states.append((b1, 0))
        # 5. Pour bucket one into bucket two
        pour_amount_1_to_2 = min(b1, bucket_two - b2)
        next_states.append((b1 - pour_amount_1_to_2, b2 + pour_amount_1_to_2))
        # 6. Pour bucket two into bucket one
        pour_amount_2_to_1 = min(b2, bucket_one - b1)
        next_states.append((b1 + pour_amount_2_to_1, b2 - pour_amount_2_to_1))

        for next_state in next_states:
            if next_state in visited:
                continue
            if next_state == forbidden_state:
                continue
            
            # Check if goal is met
            if next_state[0] == goal:
                return (steps + 1, 'one', next_state[1])
            if next_state[1] == goal:
                return (steps + 1, 'two', next_state[0])
            
            visited.add(next_state)
            queue.append((next_state, steps + 1))

    raise ValueError("Goal not reachable.")
