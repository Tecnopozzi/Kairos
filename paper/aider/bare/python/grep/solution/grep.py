def grep(pattern, flags, files):
    results = []
    
    # Parse flags
    flag_n = '-n' in flags
    flag_l = '-l' in flags
    flag_i = '-i' in flags
    flag_v = '-v' in flags
    flag_x = '-x' in flags
    
    # Prepare pattern for comparison
    search_pattern = pattern
    if flag_i:
        search_pattern = search_pattern.lower()
        
    for filename in files:
        try:
            with open(filename, 'r') as f:
                lines = f.readlines()
        except (IOError, OSError):
            continue
            
        for line_number, line in enumerate(lines, start=1):
            # Remove trailing newline for processing
            line_content = line.rstrip('\n\r')
            
            compare_line = line_content
            if flag_i:
                compare_line = compare_line.lower()
                
            match = False
            if flag_x:
                if compare_line == search_pattern:
                    match = True
            else:
                if search_pattern in compare_line:
                    match = True
                    
            if flag_v:
                match = not match
                
            if match:
                if flag_l:
                    results.append(filename)
                    break # Found a match in this file, no need to check other lines for this file
                
                # Format the output line
                output_line = ""
                if len(files) > 1:
                    output_line += f"{filename}:"
                if flag_n:
                    output_line += f"{line_number}:"
                output_line += line_content
                
                # Add newline
                output_line += '\n'
                    
                results.append(output_line)
                
    return "".join(results)
