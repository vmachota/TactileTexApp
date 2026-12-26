"""Strom stylů: skupiny a prvky; nenastavené hodnoty se dědí od nadřazené skupiny."""
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QDoubleSpinBox, QFileDialog, QHBoxLayout, QHeaderView,
                               QMenu, QPushButton, QTreeWidget, QTreeWidgetItem, QWidget)

COLUMNS = [("Název", None), ("Výška (mm)", "height_mm"), ("Textura", "texture_path"),
           ("Výška textury (mm)", "texture_height_mm"), ("Šířka vzoru (mm)", "pattern_size_mm"),
           ("Natočení (°)", "angle"), ("Invertovat", "invert")]
SPINS = {"height_mm": (0, 5, 0.1), "texture_height_mm": (0, 5, 0.1),
         "pattern_size_mm": (0.5, 200, 0.5), "angle": (-180, 180, 15)}
GRAY = "color: gray;"  # zděděná hodnota


class ClassTable(QTreeWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setColumnCount(len(COLUMNS))
        self.setHeaderLabels([name for name, _ in COLUMNS])
        self.setSelectionMode(QTreeWidget.ExtendedSelection)
        self.header().setSectionResizeMode(QHeaderView.Stretch)
        self.header().setSectionResizeMode(0, QHeaderView.Interactive)
        self.setColumnWidth(0, 220)
        self.tree, self.rows = None, []  # rows: (uzel, položka, widgety)

    def set_tree(self, tree, colors=()):
        self.clear()
        self.rows, self.tree = [], tree
        if tree is not None:
            self._add(tree.root, self, colors)
            self.refresh()

    def has_settings(self):
        return self.tree is not None and self.tree.has_settings()

    def styles(self):
        return self.tree.styles() if self.tree else []

    def selected_leaf_ids(self):
        ids = set()
        for item in self.selectedItems():
            node = next(n for n, i, _ in self.rows if i is item)
            ids.update(leaf.leaf_id for leaf in node.leaves())
        return ids

    def _add(self, node, parent, colors):
        for child in reversed(node.children):  # nahoře horní vrstva, jako v Affinity
            item = QTreeWidgetItem(parent)
            item.setText(0, child.name)
            if child.leaf_id is not None and child.leaf_id < len(colors):
                color = QColor(*map(int, colors[child.leaf_id]))
                item.setBackground(0, color)
                item.setForeground(0, QColor("black" if color.lightness() > 127 else "white"))
            self.rows.append((child, item, self._widgets(child, item)))
            self._add(child, item, colors)
            item.setExpanded(True)

    def _widgets(self, node, item):
        widgets = {}
        for column, (_, key) in enumerate(COLUMNS):
            if key in SPINS:
                low, high, step = SPINS[key]
                widget = holder = QDoubleSpinBox()
                widget.setRange(low, high)
                widget.setSingleStep(step)
                widget.setKeyboardTracking(False)
                widget.valueChanged.connect(lambda v, n=node, k=key: self._set(n, k, v))
            elif key == "invert":
                widget = holder = QCheckBox()
                widget.toggled.connect(lambda v, n=node: self._set(n, "invert", v))
            elif key == "texture_path":
                holder, widget, remove = QWidget(), QPushButton(), QPushButton("✕")
                layout = QHBoxLayout(holder)
                layout.setContentsMargins(0, 0, 0, 0)
                layout.addWidget(widget)
                layout.addWidget(remove)
                remove.setFixedWidth(28)
                remove.setToolTip("Bez textury")
                widget.clicked.connect(lambda _=False, n=node: self._pick(n))
                remove.clicked.connect(lambda _=False, n=node: self._set(n, "texture_path", ""))
            else:
                continue
            widgets[key] = widget
            self.setItemWidget(item, column, holder)
        return widgets

    def _pick(self, node):
        path, _ = QFileDialog.getOpenFileName(
            self, "Vyberte texturu", "", "Textury (*.png *.jpg *.jpeg *.svg)")
        if path:
            self._set(node, "texture_path", path)

    def _set(self, node, key, value):
        node.own[key] = value
        self.refresh()
        self.changed.emit()

    def _inherit(self, node, keys):
        for key in keys:
            node.own.pop(key, None)
        self.refresh()
        self.changed.emit()

    def refresh(self):
        """Zobrazí efektivní hodnoty; zděděné jsou šedé."""
        for node, _, widgets in self.rows:
            for key, widget in widgets.items():
                value, own = node.get(key)
                widget.blockSignals(True)
                if key == "texture_path":
                    widget.setText(Path(value).name if value else "Vybrat…")
                    widget.setToolTip(value)
                elif key == "invert":
                    widget.setChecked(value)
                elif abs(widget.value() - value) > 1e-9:
                    widget.setValue(value)
                widget.blockSignals(False)
                widget.setStyleSheet("" if own else GRAY)

    def contextMenuEvent(self, event):
        item = self.itemAt(event.pos())
        node = next((n for n, i, _ in self.rows if i is item), None)
        if node is None or not node.own:
            return
        menu = QMenu(self)
        menu.addAction("Dědit vše od nadřazené skupiny",
                       lambda _=False: self._inherit(node, list(node.own)))
        for key in node.own:
            label = next(name for name, k in COLUMNS if k == key)
            menu.addAction(f"Dědit: {label}", lambda _=False, k=key: self._inherit(node, [k]))
        menu.exec(event.globalPos())