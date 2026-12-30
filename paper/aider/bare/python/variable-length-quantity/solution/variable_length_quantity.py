def encode(numbers):
    result = []
    for number in numbers:
        if number < 0:
            raise ValueError("Value out of range")
        if number == 0:
            result.append(0)
            continue
        
        bytes_list = []
        temp = number
        while temp > 0:
            bytes_list.append(temp & 0x7F)
            temp >>= 7
        
        # The bytes are collected LSB first, but we need MSB first for VLQ
        # Also, all bytes except the last one need the MSB (bit 7) set to 1
        bytes_list.reverse()
        for i in range(len(bytes_list) - 1):
            bytes_list[i] |= 0x80
            
        result.extend(bytes_list)
    return result


def decode(bytes_):
    if not bytes_:
        return []
        
    result = []
    current_value = 0
    incomplete = False
    
    for byte in bytes_:
        current_value = (current_value << 7) | (byte & 0x7F)
        
        # Check if this is the last byte (MSB is 0)
        if not (byte & 0x80):
            result.append(current_value)
            current_value = 0
            incomplete = False
        else:
            incomplete = True
            
    if incomplete:
        raise ValueError("incomplete sequence")
        
    return result
