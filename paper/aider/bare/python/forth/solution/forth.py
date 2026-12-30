class StackUnderflowError(Exception):
    """Exception raised when Stack is not full.
       message: explanation of the error.
    """
    def __init__(self, message="Insufficient number of items in stack"):
        self.message = message


def evaluate(input_data):
    stack = []
    dictionary = {}

    def process_tokens(tokens):
        nonlocal stack
        for token in tokens:
            upper_token = token.upper()
            if upper_token in dictionary:
                # Recursively process the definition
                process_tokens(dictionary[upper_token])
            elif upper_token == '+':
                if len(stack) < 2:
                    raise StackUnderflowError("Insufficient number of items in stack")
                b = stack.pop()
                a = stack.pop()
                stack.append(a + b)
            elif upper_token == '-':
                if len(stack) < 2:
                    raise StackUnderflowError("Insufficient number of items in stack")
                b = stack.pop()
                a = stack.pop()
                stack.append(a - b)
            elif upper_token == '*':
                if len(stack) < 2:
                    raise StackUnderflowError("Insufficient number of items in stack")
                b = stack.pop()
                a = stack.pop()
                stack.append(a * b)
            elif upper_token == '/':
                if len(stack) < 2:
                    raise StackUnderflowError("Insufficient number of items in stack")
                b = stack.pop()
                a = stack.pop()
                if b == 0:
                    raise ZeroDivisionError("divide by zero")
                stack.append(a // b)
            elif upper_token == 'DUP':
                if len(stack) < 1:
                    raise StackUnderflowError("Insufficient number of items in stack")
                stack.append(stack[-1])
            elif upper_token == 'DROP':
                if len(stack) < 1:
                    raise StackUnderflowError("Insufficient number of items in stack")
                stack.pop()
            elif upper_token == 'SWAP':
                if len(stack) < 2:
                    raise StackUnderflowError("Insufficient number of items in stack")
                b = stack.pop()
                a = stack.pop()
                stack.append(b)
                stack.append(a)
            elif upper_token == 'OVER':
                if len(stack) < 2:
                    raise StackUnderflowError("Insufficient number of items in stack")
                stack.append(stack[-2])
            else:
                try:
                    num = int(token)
                    stack.append(num)
                except ValueError:
                    raise ValueError("undefined operation")

    for command in input_data:
        tokens = command.split()
        if not tokens:
            continue
        
        # Check for definition
        if tokens[0].upper() == ':':
            if len(tokens) < 3 or tokens[-1] != ';':
                raise ValueError("invalid syntax")
            
            word_name = tokens[1].upper()
            # The word being defined cannot be a number
            try:
                int(word_name)
                raise ValueError("invalid syntax")
            except ValueError:
                pass # It's a valid word name
            
            definition_tokens = tokens[2:-1]
            # Pre-process definition to resolve existing dictionary words
            resolved_def = []
            for t in definition_tokens:
                t_upper = t.upper()
                if t_upper in dictionary:
                    resolved_def.extend(dictionary[t_upper])
                else:
                    resolved_def.append(t_upper)
            
            dictionary[word_name] = resolved_def
        else:
            process_tokens(tokens)

    return stack
