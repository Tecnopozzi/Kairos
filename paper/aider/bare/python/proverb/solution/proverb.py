def proverb(*args, qualifier=None):
    if not args:
        return []
    
    lines = []
    for i in range(len(args) - 1):
        lines.append(f"For want of a {args[i]} the {args[i+1]} was lost.")
    
    if qualifier:
        last_item = f"{qualifier} {args[0]}"
    else:
        last_item = args[0]
        
    lines.append(f"And all for the want of a {last_item}.")
    
    return lines
