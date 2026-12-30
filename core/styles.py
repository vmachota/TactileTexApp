"""Strom stylů: skupiny a prvky dědí nenastavené hodnoty od nadřazené skupiny."""
from dataclasses import replace

from .depthmap import ClassStyle

KEYS = ("height_mm", "texture_path", "texture_height_mm", "pattern_size_mm", "angle", "invert",
        "stroke_height_mm", "stroke_texture", "operation")
FILL_KEYS = KEYS[:6]  # vlastnosti výplně
DEFAULT = ClassStyle()
EXTRA = {"stroke_height_mm": 0.0, "stroke_texture": False}  # vlastnosti obrysu


def _default(key):
    return getattr(DEFAULT, key) if hasattr(DEFAULT, key) else EXTRA[key]


class Node:
    """Skupina nebo prvek. Prvek má výplň (fill_id) a/nebo obrys (stroke_id) = čísla v mřížce skupin."""

    def __init__(self, name, parent=None):
        self.name, self.parent = name, parent
        self.fill_id = self.stroke_id = None
        self.style_ref = None  # přiřazený styl ze správce stylů
        self.image = False     # vložený obrázek
        self.href = ""         # u obrázku začátek odkazu
        self.children, self.own = [], {}  # own = hodnoty nastavené přímo na tomto uzlu
        if parent:
            parent.children.append(self)

    def get(self, key):
        """Vrátí (hodnota, zdroj): "own", "style", "inherited" nebo "default".
        Pořadí: vlastní hodnota, styl prvku, pak totéž u nadřazených skupin."""
        node = self
        while node:
            if key in node.own:
                return node.own[key], "own" if node is self else "inherited"
            if node.style_ref:
                return node.style_ref.values[key], "style" if node is self else "inherited"
            node = node.parent
        return _default(key), "default"

    def inherited(self, key):
        """Hodnota, kterou by uzel měl bez vlastního nastavení."""
        own = self.own.pop(key, None)
        value = self.get(key)[0]
        if own is not None:
            self.own[key] = own
        return value

    def style(self, kind="fill"):
        operation = self.get("operation")[0]
        if kind == "stroke":  # obrys: vlastní výška, textura výplně jen na přání
            height = self.get("stroke_height_mm")[0]
            if self.get("stroke_texture")[0]:
                return replace(self.style(), height_mm=height)
            return ClassStyle(height_mm=height, operation=operation)
        return ClassStyle(**{key: self.get(key)[0] for key in FILL_KEYS}, operation=operation)

    def detach(self):
        self.parent.children.remove(self)

    def attach(self, parent, index=None):
        parent.children.insert(len(parent.children) if index is None else index, self)
        self.parent = parent

    def inside(self, other):
        """Je tento uzel uzlem other, nebo leží pod ním?"""
        node = self
        while node:
            if node is other:
                return True
            node = node.parent
        return False

    def ids(self):
        """Čísla skupin pixelů v tomto uzlu a pod ním."""
        for value in (self.fill_id, self.stroke_id):
            if value is not None:
                yield value
        for child in self.children:
            yield from child.ids()

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()


class StyleTree:
    def __init__(self):
        self.root = Node("root")
        self.leaves = []  # (uzel, "fill" nebo "stroke"), pozice = číslo skupiny v mřížce

    def add(self, name, parent, fill=False, stroke=False):
        node = Node(name, parent)
        for kind, wanted in (("fill", fill), ("stroke", stroke)):
            if wanted:
                setattr(node, kind + "_id", len(self.leaves))
                self.leaves.append((node, kind))
        return node

    @staticmethod
    def group(nodes, name="Nová skupina"):
        """Vloží uzly do nové skupiny na místo prvního z nich. Čísla skupin pixelů se nemění."""
        parent = nodes[0].parent
        index = parent.children.index(nodes[0])
        group = Node(name)
        for node in nodes:
            node.detach()
        group.attach(parent, index)
        for node in nodes:
            node.attach(group)
        return group

    @staticmethod
    def dissolve(node):
        """Rozpustí skupinu: její obsah přejde na její místo v nadřazené skupině."""
        parent, index, children = node.parent, node.parent.children.index(node), list(node.children)
        node.detach()
        for child in children:
            child.detach()
        for offset, child in enumerate(children):
            child.attach(parent, index + offset)

    @staticmethod
    def move_sibling(node, direction):
        """Posune uzel mezi sourozenci (v seznamu je horní vrstva poslední, proto +1 = o řádek výš)."""
        siblings = node.parent.children
        i, j = siblings.index(node), siblings.index(node) + direction
        if 0 <= j < len(siblings):
            siblings[i], siblings[j] = siblings[j], siblings[i]

    def styles(self):
        """Efektivní styl každé skupiny pixelů, indexovaný číslem v mřížce."""
        return [node.style(kind) for node, kind in self.leaves]

    def has_settings(self):
        return any(node.own or node.style_ref for node in self.root.walk())

    def reset_values(self):
        for node in self.root.walk():
            node.own.clear()
            node.style_ref = None

    @classmethod
    def flat(cls, count):
        tree = cls()
        for i in range(count):
            tree.add(f"Skupina {i + 1}", tree.root, fill=True)
        return tree


class Style:
    """Pojmenovaná úplná sada hodnot; změna se projeví u všech prvků, které ji používají."""

    def __init__(self, name):
        self.name = name
        self.values = {key: _default(key) for key in KEYS}


class StyleLibrary:
    def __init__(self):
        self.styles = []

    def next_name(self):
        number = len(self.styles) + 1
        while any(style.name == f"Styl {number}" for style in self.styles):
            number += 1
        return f"Styl {number}"

    def add(self, name=None, values=None):
        style = Style(name or self.next_name())
        if values:
            style.values.update(values)
        self.styles.append(style)
        return style

    def remove(self, style):
        self.styles.remove(style)