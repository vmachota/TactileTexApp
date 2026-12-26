"""Strom stylů: skupiny a prvky dědí nenastavené hodnoty od nadřazené skupiny."""
from .depthmap import ClassStyle

KEYS = ("height_mm", "texture_path", "texture_height_mm", "pattern_size_mm", "angle", "invert")
DEFAULT = ClassStyle()


class Node:
    def __init__(self, name, parent=None, leaf_id=None):
        self.name, self.parent, self.leaf_id = name, parent, leaf_id  # leaf_id = číslo v mřížce skupin
        self.children, self.own = [], {}  # own = hodnoty nastavené přímo na tomto uzlu
        if parent:
            parent.children.append(self)

    def get(self, key):
        """Vrátí (hodnota, je nastavená přímo na tomto uzlu?)."""
        node = self
        while node:
            if key in node.own:
                return node.own[key], node is self
            node = node.parent
        return getattr(DEFAULT, key), False

    def style(self):
        return ClassStyle(**{key: self.get(key)[0] for key in KEYS})

    def leaves(self):
        if self.leaf_id is not None:
            yield self
        for child in self.children:
            yield from child.leaves()

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()


class StyleTree:
    def __init__(self):
        self.root = Node("root")
        self.leaves = []

    def add(self, name, parent, leaf=False):
        node = Node(name, parent, len(self.leaves) if leaf else None)
        if leaf:
            self.leaves.append(node)
        return node

    def styles(self):
        """Efektivní styl každého listu, indexovaný číslem skupiny v mřížce."""
        return [leaf.style() for leaf in self.leaves]

    def has_settings(self):
        return any(node.own for node in self.root.walk())

    @classmethod
    def flat(cls, count):
        tree = cls()
        for i in range(count):
            tree.add(f"Skupina {i + 1}", tree.root, leaf=True)
        return tree
