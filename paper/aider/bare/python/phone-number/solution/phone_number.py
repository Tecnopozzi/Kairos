class PhoneNumber:
    def __init__(self, number):
        self.number = self.clean(number)

    def clean(self, number):
        # Check for letters
        if any(c.isalpha() for c in number):
            raise ValueError("letters not permitted")
        
        # Check for punctuation (anything that is not a digit, space, or allowed punctuation like + - . ()
        # The allowed punctuation in examples are +, -, ., (, )
        # Any other punctuation should raise an error.
        allowed_punctuation = set("+-(). ")
        if any(c in number and c not in allowed_punctuation and not c.isdigit() for c in number):
             raise ValueError("punctuations not permitted")

        # Extract only digits
        digits = ''.join(c for c in number if c.isdigit())

        # Check length and handle country code
        if len(digits) < 10:
            raise ValueError("must not be fewer than 10 digits")
        elif len(digits) > 11:
            raise ValueError("must not be greater than 11 digits")
        
        if len(digits) == 11:
            if digits[0] != '1':
                raise ValueError("11 digits must start with 1")
            digits = digits[1:]

        # Now digits should be 10 digits long
        # Area code is first 3 digits, Exchange code is next 3 digits
        area_code = digits[0:3]
        exchange_code = digits[3:6]

        # Validate Area Code
        if area_code[0] == '0':
            raise ValueError("area code cannot start with zero")
        if area_code[0] == '1':
            raise ValueError("area code cannot start with one")

        # Validate Exchange Code
        if exchange_code[0] == '0':
            raise ValueError("exchange code cannot start with zero")
        if exchange_code[0] == '1':
            raise ValueError("exchange code cannot start with one")

        return digits

    @property
    def area_code(self):
        return self.number[:3]

    def pretty(self):
        return f"({self.number[:3]})-{self.number[3:6]}-{self.number[6:]}"
