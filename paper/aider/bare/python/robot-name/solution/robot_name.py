import random
import string

class Robot:
    _used_names = set()

    def __init__(self):
        self.name = self._generate_name()

    def reset(self):
        self.name = self._generate_name()

    def _generate_name(self):
        while True:
            letters = ''.join(random.choices(string.ascii_uppercase, k=2))
            digits = ''.join(random.choices(string.digits, k=3))
            new_name = f"{letters}{digits}"
            if new_name not in self._used_names:
                self._used_names.add(new_name)
                return new_name
