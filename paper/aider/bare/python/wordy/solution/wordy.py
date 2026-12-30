def answer(question):
    if not question.startswith("What is "):
        raise ValueError("unknown operation")
    
    if not question.endswith("?"):
        raise ValueError("syntax error")
        
    expression = question[8:-1].strip()
    
    if not expression:
        raise ValueError("syntax error")
        
    tokens = expression.split()
    
    # Map operations
    operations = {
        "plus": "+",
        "minus": "-",
        "multiplied": "*",
        "divided": "/",
        "raised": "**"
    }
    
    # Helper to check if token is a number (including negative)
    def is_number(token):
        try:
            int(token)
            return True
        except ValueError:
            return False
            
    # Helper to check if token is an operation
    def is_operation(token):
        return token in operations
        
    if not tokens:
        raise ValueError("syntax error")
        
    # First token must be a number
    if not is_number(tokens[0]):
        raise ValueError("syntax error")
        
    current_value = int(tokens[0])
    index = 1
    
    while index < len(tokens):
        # Expect an operation
        if is_operation(tokens[index]):
            op = operations[tokens[index]]
            index += 1
            
            # Expect a number after operation
            if index >= len(tokens) or not is_number(tokens[index]):
                raise ValueError("syntax error")
                
            next_value = int(tokens[index])
            index += 1
            
            if op == "+":
                current_value += next_value
            elif op == "-":
                current_value -= next_value
            elif op == "*":
                current_value *= next_value
            elif op == "/":
                current_value /= next_value
            elif op == "**":
                current_value **= next_value
        else:
            # If it's not an operation, it's either a number (syntax error: two numbers in a row)
            # or an unknown word (syntax error: malformed)
            raise ValueError("syntax error")
            
    return current_value
