def transpose(text):
    if not text:
        return ""
    
    rows = text.split('\n')
    max_len = max(len(row) for row in rows)
    
    result = []
    for col in range(max_len):
        new_row_chars = []
        for row_idx in range(len(rows)):
            if col < len(rows[row_idx]):
                new_row_chars.append(rows[row_idx][col])
            else:
                # Check if there are any subsequent rows that have a character at this column index
                # If so, we need to pad with a space to maintain alignment (pad to the left)
                has_subsequent_char = False
                for next_row_idx in range(row_idx + 1, len(rows)):
                    if col < len(rows[next_row_idx]):
                        has_subsequent_char = True
                        break
                
                if has_subsequent_char:
                    new_row_chars.append(' ')
                # If no subsequent row has a char at this col, we don't pad (don't pad to the right)
        
        result.append("".join(new_row_chars))
        
    return '\n'.join(result)
