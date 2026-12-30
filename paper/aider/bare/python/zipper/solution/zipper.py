class Zipper:
    def __init__(self, focus, path=None):
        self.focus = focus
        self.path = path or []

    @staticmethod
    def from_tree(tree):
        return Zipper(tree)

    def value(self):
        return self.focus['value']

    def set_value(self, new_value):
        if self.focus['value'] == new_value:
            return self
        
        new_focus = dict(self.focus)
        new_focus['value'] = new_value
        
        # Rebuild path with updated parents
        new_path = []
        current = new_focus
        for direction, parent in self.path:
            new_parent = dict(parent)
            new_parent[direction] = current
            new_path.append((direction, new_parent))
            current = new_parent
            
        return Zipper(current, new_path)

    def left(self):
        if self.focus['left'] is None:
            return None
        new_path = self.path + [('left', self.focus)]
        return Zipper(self.focus['left'], new_path)

    def set_left(self, new_left):
        if self.focus['left'] == new_left:
            return self

        new_focus = dict(self.focus)
        new_focus['left'] = new_left
        
        # Rebuild path with updated parents
        new_path = []
        current = new_focus
        for direction, parent in self.path:
            new_parent = dict(parent)
            new_parent[direction] = current
            new_path.append((direction, new_parent))
            current = new_parent
            
        return Zipper(current, new_path)

    def right(self):
        if self.focus['right'] is None:
            return None
        new_path = self.path + [('right', self.focus)]
        return Zipper(self.focus['right'], new_path)

    def set_right(self, new_right):
        if self.focus['right'] == new_right:
            return self

        new_focus = dict(self.focus)
        new_focus['right'] = new_right
        
        # Rebuild path with updated parents
        new_path = []
        current = new_focus
        for direction, parent in self.path:
            new_parent = dict(parent)
            new_parent[direction] = current
            new_path.append((direction, new_parent))
            current = new_parent
            
        return Zipper(current, new_path)

    def up(self):
        if not self.path:
            return None
        parent_step, parent_focus = self.path[-1]
        return Zipper(parent_focus, self.path[:-1])

    def to_tree(self):
        if not self.path:
            return self.focus
        zipper = self
        while zipper.path:
            zipper = zipper.up()
        return zipper.focus
