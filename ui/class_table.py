"""Strom skupin a prvků; hodnoty pocházejí z prvku, jeho stylu nebo nadřazené skupiny."""
from collections import Counter

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHeaderView, QInputDialog, QTreeWidget, QTreeWidgetItem

from core.styles import KEYS

from .cells import CHECKS, COLUMNS, SPINS, Combo, make_cell, show_value
from .group_dialogs import NewStyleDialog

DEFAULT_TIPS = {key: "Smazáním hodnoty se převezme od nadřazené skupiny" for key in SPINS}


class ClassTable(QTreeWidget):
    changed = Signal()

    def __init__(self, library):
        super().__init__()
        self.library = library
        self.setColumnCount(2 + len(COLUMNS))
        self.setHeaderLabels(["Název", "Styl"] + [name for name, _ in COLUMNS])
        self.setSelectionMode(QTreeWidget.ExtendedSelection)
        self.header().setSectionResizeMode(QHeaderView.Stretch)
        self.header().setSectionResizeMode(0, QHeaderView.Interactive)
        self.setColumnWidth(0, 220)
        self.tree, self.rows, self._building = None, [], False  # rows: (uzel, položka, widgety, výběr stylu)
        self.itemChanged.connect(self._renamed)

    def set_tree(self, tree, colors=()):
        self._colors = colors
        self._building = True
        self.clear()
        self.rows, self.tree = [], tree
        if tree is not None:
            self._add(tree.root, self, colors)
            self.refresh()
        self._building = False

    def has_settings(self):
        return self.tree is not None and self.tree.has_settings()

    def styles(self):
        return self.tree.styles() if self.tree else []

    def selected_nodes(self):
        """Vybrané uzly bez těch, jejichž nadřazená skupina je také vybraná, v pořadí stromu."""
        if self.tree is None:
            return []
        chosen = [node for node, item, *_ in self.rows if item.isSelected()]
        order = {id(node): i for i, node in enumerate(self.tree.root.walk())}
        top = [n for n in chosen if not any(m is not n and n.parent.inside(m) for m in chosen)]
        return sorted(top, key=lambda n: order[id(n)])

    def _edited(self, select=()):
        """Po změně struktury se tabulka postaví znovu; id skupin pixelů zůstávají stejná."""
        self.set_tree(self.tree, self._colors)
        for node, item, *_ in self.rows:
            item.setSelected(any(node is chosen for chosen in select))
        self.changed.emit()

    def group_selected(self):
        nodes = self.selected_nodes()
        if nodes:
            self._edited([self.tree.group(nodes)])

    def dissolve_selected(self):
        groups = [n for n in self.selected_nodes() if n.children and n.fill_id is None and n.stroke_id is None]
        moved = [child for group in groups for child in group.children]
        for group in groups:
            self.tree.dissolve(group)
        if groups:
            self._edited(moved)

    def move_selected(self, direction):
        """direction +1 = o řádek výš (nahoře je horní vrstva), -1 = níž."""
        nodes = self.selected_nodes()
        for node in (reversed(nodes) if direction > 0 else nodes):
            self.tree.move_sibling(node, direction)
        if nodes:
            self._edited(nodes)

    def move_selected_into(self):
        nodes = self.selected_nodes()
        if not nodes:
            return
        targets = [(self.tree.root, "(nejvyšší úroveň)")]

        def collect(parent, depth):
            for child in reversed(parent.children):
                is_group = child.children or (child.fill_id is None and child.stroke_id is None)
                if is_group and not any(child.inside(moved) for moved in nodes):
                    targets.append((child, "    " * depth + child.name))
                collect(child, depth + 1)

        collect(self.tree.root, 1)
        labels = [label for _, label in targets]
        label, accepted = QInputDialog.getItem(self, "Přesunout do skupiny", "Cílová skupina", labels, 0, False)
        if accepted:
            target = targets[labels.index(label)][0]
            for node in nodes:
                node.detach()
                node.attach(target)
            self._edited(nodes)

    def selected_leaf_ids(self):
        ids = set()
        for item in self.selectedItems():
            node = next(n for n, i, *_ in self.rows if i is item)
            ids.update(node.ids())
        return ids

    def _renamed(self, item, column):
        if not self._building and column == 0:
            node = next(n for n, i, *_ in self.rows if i is item)
            node.name = item.text(0)

    def _add(self, node, parent, colors):
        for child in reversed(node.children):  # nahoře horní vrstva, jako v Affinity
            item = QTreeWidgetItem(parent)
            item.setText(0, child.name)
            item.setFlags(item.flags() | Qt.ItemIsEditable)  # název lze přejmenovat
            color_id = child.fill_id if child.fill_id is not None else child.stroke_id
            if color_id is not None and color_id < len(colors):
                color = QColor(*map(int, colors[color_id]))
                item.setBackground(0, color)
                item.setForeground(0, QColor("black" if color.lightness() > 127 else "white"))
            combo = Combo()
            combo.currentIndexChanged.connect(lambda i, n=child: self._assign(n, i))
            self.setItemWidget(item, 1, combo)
            widgets = {}
            for column, (_, key) in enumerate(COLUMNS, start=2):
                widget, holder = make_cell(self, key, lambda v, n=child, k=key: self._set(n, k, v),
                                           lambda n=child, k=key: self._inherit(n, k))
                widgets[key] = widget
                self.setItemWidget(item, column, holder)
            self.rows.append((child, item, widgets, combo))
            self._add(child, item, colors)
            item.setExpanded(True)

    def _set(self, node, key, value):
        if node.style_ref:  # prvek se stylem: změna upraví styl, tedy všechny prvky, které ho používají
            node.style_ref.values[key] = value
        elif key in CHECKS + ("operation",) and value == node.inherited(key):  # návrat na zděděnou hodnotu
            node.own.pop(key, None)
        else:
            node.own[key] = value
        self.refresh()
        self.changed.emit()

    def _inherit(self, node, key):
        """Smazání hodnoty: vlastní hodnota se zruší, u prvku se stylem se smaže jen textura."""
        if node.style_ref:
            if key == "texture_path":
                node.style_ref.values[key] = ""
        else:
            node.own.pop(key, None)
        self.refresh()
        self.changed.emit()

    def _new_style(self, node):
        """Dialog pro nový styl; hodnoty se předvyplní podle prvku, název navrhne knihovna."""
        dialog = NewStyleDialog(self, self.library.next_name(), {k: node.get(k)[0] for k in KEYS})
        if dialog.exec():
            node.style_ref = self.library.add(dialog.style_name(), dialog.values)
            node.own.clear()
            self.changed.emit()
        self.refresh()

    def _assign(self, node, index):
        if index == len(self.library.styles) + 1:  # volba "Nový styl…"
            QTimer.singleShot(0, lambda: self._new_style(node))
            return
        node.style_ref = self.library.styles[index - 1] if index > 0 else None
        if node.style_ref:
            node.own.clear()  # hodnoty prvku se stylem určuje jen styl
        self.refresh()
        self.changed.emit()

    def refresh(self):
        """Zobrazí efektivní hodnoty a seznam stylů."""
        styles = self.library.styles
        names = ["—"] + [style.name for style in styles] + ["＋ Nový styl…"]
        usage = Counter(id(node.style_ref) for node, *_ in self.rows if node.style_ref)
        for node, _, widgets, combo in self.rows:
            combo.blockSignals(True)
            if [combo.itemText(i) for i in range(combo.count())] != names:
                combo.clear()
                combo.addItems(names)
            combo.setCurrentIndex(styles.index(node.style_ref) + 1 if node.style_ref in styles else 0)
            combo.blockSignals(False)
            for key, widget in widgets.items():
                value, source = node.get(key)
                show_value(key, widget, value, source)
                if key != "texture_path":
                    widget.setToolTip(
                        f"Změní styl „{node.style_ref.name}“ u všech, kdo ho používají "
                        f"({usage[id(node.style_ref)]})" if source == "style" else DEFAULT_TIPS.get(key, ""))