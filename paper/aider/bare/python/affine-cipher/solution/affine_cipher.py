import string


def encode(plain_text, a, b):
    m = 26
    if gcd(a, m) != 1:
        raise ValueError("a and m must be coprime.")
    
    # Build translation table for letters
    # We want to map 'a'->0, 'b'->1, ..., 'z'->25
    # And encrypt using E(x) = (a*x + b) % m
    
    encrypted_chars = []
    for char in plain_text.lower():
        if char in string.ascii_lowercase:
            x = ord(char) - ord('a')
            y = (a * x + b) % m
            encrypted_chars.append(chr(y + ord('a')))
        elif char.isdigit():
            encrypted_chars.append(char)
        # Spaces and punctuation are excluded
    
    result = "".join(encrypted_chars)
    
    # Group into chunks of 5
    chunks = []
    for i in range(0, len(result), 5):
        chunks.append(result[i:i+5])
    
    return " ".join(chunks)


def decode(ciphered_text, a, b):
    m = 26
    if gcd(a, m) != 1:
        raise ValueError("a and m must be coprime.")
        
    # Find modular multiplicative inverse of a mod m
    a_inv = mod_inverse(a, m)
    
    # Remove spaces from ciphered_text as they are just formatting
    ciphered_text = ciphered_text.replace(" ", "")
    
    decrypted_chars = []
    for char in ciphered_text:
        if char in string.ascii_lowercase:
            y = ord(char) - ord('a')
            # D(y) = a^-1 * (y - b) mod m
            x = (a_inv * (y - b)) % m
            decrypted_chars.append(chr(x + ord('a')))
        elif char.isdigit():
            decrypted_chars.append(char)
            
    return "".join(decrypted_chars)


def gcd(a, b):
    while b:
        a, b = b, a % b
    return a


def mod_inverse(a, m):
    # Extended Euclidean Algorithm to find modular inverse
    # Returns x such that (a * x) % m == 1
    m0 = m
    y = 0
    x = 1
    
    if m == 1:
        return 0
        
    a_orig = a
    while a > 1:
        # q is quotient
        q = a // m
        t = m
        
        # m is remainder now, process same as euclid's algo
        m = a % m
        a = t
        t = y
        
        # Update y and x
        y = x - q * y
        x = t
        
    # Make x positive
    if x < 0:
        x = x + m0
        
    return x
