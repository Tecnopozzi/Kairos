NODE, EDGE, ATTR = range(3)


class Node:
    def __init__(self, name, attrs):
        self.name = name
        self.attrs = attrs

    def __eq__(self, other):
        return self.name == other.name and self.attrs == other.attrs

    def __lt__(self, other):
        return self.name < other.name


class Edge:
    def __init__(self, src, dst, attrs):
        self.src = src
        self.dst = dst
        self.attrs = attrs

    def __eq__(self, other):
        return (self.src == other.src and
                self.dst == other.dst and
                self.attrs == other.attrs)

    def __lt__(self, other):
        if self.src == other.src:
            return self.dst < other.dst
        return self.src < other.src


class Graph:
    def __init__(self, data=None):
        self.nodes = []
        self.edges = []
        self.attrs = {}

        if data is None:
            return

        if not isinstance(data, (list, tuple)):
            raise TypeError("Graph data malformed")

        for item in data:
            if not isinstance(item, tuple):
                raise TypeError("Graph data malformed")
            if len(item) == 0:
                raise TypeError("Graph item incomplete")

            kind = item[0]

            if kind == NODE:
                if len(item) != 3:
                    raise ValueError("Node is malformed")
                name = item[1]
                attrs = item[2]

                if not isinstance(name, str):
                    raise ValueError("Node is malformed")
                
                if not isinstance(attrs, dict):
                    raise ValueError("Node is malformed")
                
                for key, value in attrs.items():
                    if not isinstance(key, str) or not isinstance(value, str):
                        raise ValueError("Node is malformed")

                self.nodes.append(Node(name, attrs))

            elif kind == EDGE:
                if len(item) != 4:
                    raise ValueError("Edge is malformed")
                src = item[1]
                dst = item[2]
                attrs = item[3]

                if not isinstance(src, str) or not isinstance(dst, str):
                    raise ValueError("Edge is malformed")
                
                if not isinstance(attrs, dict):
                    raise ValueError("Edge is malformed")
                
                for key, value in attrs.items():
                    if not isinstance(key, str) or not isinstance(value, str):
                        raise ValueError("Edge is malformed")

                self.edges.append(Edge(src, dst, attrs))

            elif kind == ATTR:
                if len(item) != 3:
                    raise ValueError("Attribute is malformed")
                key = item[1]
                value = item[2]

                if not isinstance(key, str) or not isinstance(value, str):
                    raise ValueError("Attribute is malformed")

                self.attrs[key] = value

            else:
                raise ValueError("Unknown item")

    def __iter__(self):
        return iter(sorted(self.nodes) + sorted(self.edges) + sorted(self.attrs.items()))

    def __len__(self):
        return len(self.nodes) + len(self.edges) + len(self.attrs)

    def __contains__(self, item):
        return item in self.nodes or item in self.edges or item in self.attrs
