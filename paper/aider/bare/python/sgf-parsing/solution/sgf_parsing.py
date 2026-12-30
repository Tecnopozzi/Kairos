class SgfTree:
    def __init__(self, properties=None, children=None):
        self.properties = properties or {}
        self.children = children or []

    def __eq__(self, other):
        if not isinstance(other, SgfTree):
            return False
        for key, value in self.properties.items():
            if key not in other.properties:
                return False
            if other.properties[key] != value:
                return False
        for key in other.properties.keys():
            if key not in self.properties:
                return False
        if len(self.children) != len(other.children):
            return False
        for child, other_child in zip(self.children, other.children):
            if child != other_child:
                return False
        return True

    def __ne__(self, other):
        return not self == other


def parse(input_string):
    if not input_string:
        raise ValueError("tree missing")
    
    if input_string[0] != '(':
        raise ValueError("tree missing")
    if input_string[-1] != ')':
        raise ValueError("tree missing")
        
    # Remove outer parentheses
    content = input_string[1:-1]
    
    if not content:
        raise ValueError("tree with no nodes")
        
    # Parse the tree structure
    # The content inside the outer parens is a sequence of nodes.
    # A node starts with ';'.
    # We parse a sequence of nodes.
    root, end_index = _parse_node_sequence(content, 0)
    
    if end_index != len(content):
        raise ValueError("tree missing")
        
    return root


def _parse_node_sequence(content, index):
    """
    Parses a sequence of nodes starting at index.
    A node sequence is one or more ';' delimited property lists.
    Returns (SgfTree, new_index)
    """
    if index >= len(content) or content[index] != ';':
        raise ValueError("tree missing")
        
    properties = {}
    index += 1  # consume ';'
    
    # Parse properties for this node
    while index < len(content) and content[index] != ';' and content[index] != ')':
        if content[index] == '(':
            raise ValueError("tree missing")
            
        # Parse key
        if not content[index].isupper():
            raise ValueError("property must be in uppercase")
            
        key = ""
        while index < len(content) and content[index].isupper():
            key += content[index]
            index += 1
            
        if not key:
            raise ValueError("property must be in uppercase")
            
        if index >= len(content) or content[index] != '[':
            raise ValueError("properties without delimiter")
            
        # Parse first value
        index += 1  # consume '['
        value, index = _parse_text(content, index)
        
        if key not in properties:
            properties[key] = [value]
        else:
            properties[key].append(value)
            
        # Parse additional values for the same key
        while index < len(content) and content[index] == '[':
            index += 1  # consume '['
            value, index = _parse_text(content, index)
            properties[key].append(value)
            
    # Create node
    node = SgfTree(properties=properties)
    
    # If we hit a ';', it means there are more nodes in this sequence (siblings in the parent's view, but children of the current logical node in SGF tree structure? No.)
    # In SGF: (;A;B) is a single node with properties A and B.
    # (;A)(;B) is a root node with property A, and a child node with property B.
    # Wait, the structure is:
    # Tree = Node Sequence
    # Node Sequence = Node | Node Node Sequence
    # Node = ';' PropertyList (';' PropertyList)*
    # Actually, SGF spec:
    # Game Tree = Node Sequence
    # Node Sequence = Node | Node Node Sequence
    # Node = ';' PropertyList (';' PropertyList)*
    # So (;A;B) is one node with A and B.
    # (;A)(;B) is a node with A, followed by a node with B as a child.
    
    # My previous logic treated ';' as a separator between nodes in a sequence, but also allowed multiple ';' in one node.
    # Let's re-read the structure carefully.
    # (;A;B) -> One node with properties A and B.
    # (;A)(;B) -> Root node with A, child node with B.
    
    # So, inside a Node Sequence, we can have multiple Nodes.
    # A Node starts with ';'.
    # A Node consists of a Property List, optionally followed by ';' and another Property List.
    # These subsequent Property Lists are part of the SAME node.
    
    # So, if we see ';', we are still in the same node, parsing more properties.
    # If we see '(', we are starting a child node.
    # If we see ')', we are ending the current Node Sequence.
    
    # Let's refactor _parse_node_sequence to handle this correctly.
    # It should parse one or more Nodes.
    
    # Actually, let's look at the structure again.
    # parse() calls _parse_node_sequence on the content inside the outer parens.
    # _parse_node_sequence should return the root of the tree.
    # The root is a Node Sequence.
    # A Node Sequence is a list of Nodes.
    # The first Node in the sequence is the root of the tree.
    # Subsequent Nodes in the sequence are children of the previous node? No.
    # In SGF, a Node Sequence is a linear list of nodes.
    # (;A)(;B) -> Node A is followed by Node B. Node B is a child of Node A.
    # (;A;B) -> Node A and B are properties of the same node.
    
    # So, _parse_node_sequence should parse a list of Nodes.
    # The first node becomes the parent of the second, etc.
    
    # Let's restart the logic for _parse_node_sequence.
    
    nodes = []
    
    while index < len(content) and content[index] != ')':
        if content[index] != ';':
            raise ValueError("tree missing")
            
        # Parse a single node
        node_props = {}
        index += 1 # consume ';'
        
        while index < len(content) and content[index] != ';' and content[index] != ')' and content[index] != '(':
            if content[index] == '(':
                raise ValueError("tree missing")
                
            if not content[index].isupper():
                raise ValueError("property must be in uppercase")
                
            key = ""
            while index < len(content) and content[index].isupper():
                key += content[index]
                index += 1
                
            if not key:
                raise ValueError("property must be in uppercase")
                
            if index >= len(content) or content[index] != '[':
                raise ValueError("properties without delimiter")
                
            index += 1 # consume '['
            value, index = _parse_text(content, index)
            
            if key not in node_props:
                node_props[key] = [value]
            else:
                node_props[key].append(value)
                
            while index < len(content) and content[index] == '[':
                index += 1 # consume '['
                value, index = _parse_text(content, index)
                node_props[key].append(value)
        
        nodes.append(SgfTree(properties=node_props))
        
        # If next char is ';', continue parsing properties for the same node
        if index < len(content) and content[index] == ';':
            continue
            
        # If next char is '(', it's a child node
        if index < len(content) and content[index] == '(':
            break
            
        # If next char is ')', end of sequence
        if index < len(content) and content[index] == ')':
            break
            
        # If end of content
        if index >= len(content):
            break
            
    if not nodes:
        raise ValueError("tree with no nodes")
        
    # Link nodes: nodes[0] is root, nodes[1] is child of nodes[0], etc.
    for i in range(len(nodes) - 1):
        nodes[i].children.append(nodes[i+1])
        
    root = nodes[0]
    
    # Now parse children for the last node in the sequence
    # The last node might have children starting with '('
    last_node = nodes[-1]
    children = []
    while index < len(content) and content[index] == '(':
        child_node, index = _parse_tree(content, index)
        children.append(child_node)
        
    last_node.children = children
    
    return root, index


def _parse_tree(content, index):
    """
    Parses a single tree node starting at index.
    Assumes content[index] == '('
    Returns (SgfTree, new_index)
    """
    if content[index] != '(':
        raise ValueError("tree missing")
        
    index += 1  # consume '('
    
    # Parse node sequence inside
    node, index = _parse_node_sequence(content, index)
    
    if index >= len(content) or content[index] != ')':
        raise ValueError("tree missing")
        
    index += 1  # consume ')'
    return node, index


def _parse_text(content, index):
    """
    Parses a text value starting at index.
    Assumes content[index] is the first character of the text (after '[')
    Returns (value, new_index)
    """
    value = ""
    while index < len(content) and content[index] != ']':
        char = content[index]
        if char == '\\':
            index += 1
            if index >= len(content):
                raise ValueError("properties without delimiter")
            next_char = content[index]
            if next_char == '\n':
                # Escaped newline is removed
                pass
            elif next_char in ' \t\r\f\v':
                # Escaped whitespace becomes space
                value += ' '
            else:
                # Other escaped characters are inserted as-is
                value += next_char
        else:
            if char == '\n':
                value += char
            elif char in ' \t\r\f\v':
                value += ' '
            else:
                value += char
        index += 1
        
    if index >= len(content):
        raise ValueError("properties without delimiter")
        
    # Consume ']'
    index += 1
    return value, index
