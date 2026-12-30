class InputCell:
    def __init__(self, initial_value):
        self._value = initial_value
        self._dependents = []

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, new_value):
        if self._value != new_value:
            self._value = new_value
            for dependent in self._dependents:
                dependent.update()

    def add_dependent(self, dependent):
        self._dependents.append(dependent)


class ComputeCell:
    def __init__(self, inputs, compute_function):
        self._inputs = inputs
        self._compute_function = compute_function
        self._value = self._compute_value()
        self._dependents = []
        self._callbacks = []
        
        # Register this compute cell as a dependent of its input cells
        for input_cell in inputs:
            input_cell.add_dependent(self)

    @property
    def value(self):
        return self._value

    def _compute_value(self):
        return self._compute_function([cell.value for cell in self._inputs])

    def update(self):
        new_value = self._compute_value()
        if self._value != new_value:
            self._value = new_value
            self._notify_callbacks()
            for dependent in self._dependents:
                dependent.update()

    def add_callback(self, callback):
        self._callbacks.append(callback)

    def remove_callback(self, callback):
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify_callbacks(self):
        for callback in self._callbacks:
            callback(self._value)
