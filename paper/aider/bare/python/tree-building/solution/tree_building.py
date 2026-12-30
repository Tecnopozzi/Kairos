class Record:
    def __init__(self, record_id, parent_id):
        self.record_id = record_id
        self.parent_id = parent_id


class Node:
    def __init__(self, node_id):
        self.node_id = node_id
        self.children = []


def BuildTree(records):
    # Sort records by record_id
    records.sort(key=lambda x: x.record_id)
    
    if not records:
        return None

    # Validate and build parent-child relationships
    # We also validate contiguity and ID ranges during this pass
    
    # Check for root node existence and basic structure
    # The records must contain exactly one node with record_id 0
    # And all IDs must be contiguous from 0 to N-1
    
    for i, record in enumerate(records):
        if record.record_id != i:
            raise ValueError("Record id is invalid or out of order.")

    nodes = {}
    for record in records:
        nodes[record.record_id] = Node(record.record_id)

    for record in records:
        rid = record.record_id
        pid = record.parent_id
        
        # Check for cycle/self-parenting
        if rid == pid:
            if rid != 0:
                raise ValueError("Only root should have equal record and parent id.")
            continue
        
        # Check for invalid parent relationship
        if pid >= rid:
            raise ValueError("Node parent_id should be smaller than it's record_id.")
            
        # Check if parent exists (should be guaranteed by sorting and contiguity check above, 
        # but pid < rid ensures pid is a valid index if we assume 0..N-1)
        if pid not in nodes:
            raise ValueError("Record id is invalid or out of order.")
            
        nodes[pid].children.append(nodes[rid])

    return nodes[0]
