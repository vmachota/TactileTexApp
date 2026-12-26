"""Správce stylů: přidání, odebrání a úprava pojmenovaných sad hodnot."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QHBoxLayout, QHeaderView, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .cells import COLUMNS, make_cell, show_value


class StyleManager(QWidget):
    changed = Signal()
    removed = Signal(object)  # odebraný styl

    def __init__(self, library):
        super().__init__()
        self.library, self._building = library, False
        self.widgets = {}  # (id stylu, vlastnost) -> widget s hodnotou
        self.table = QTableWidget(0, 1 + len(COLUMNS))
        self.table.setHorizontalHeaderLabels(["Název"] + [name for name, _ in COLUMNS])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Interactive)
        self.table.setColumnWidth(0, 220)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        rows = self.table.verticalHeader()
        rows.setSectionResizeMode(QHeaderView.Fixed)  # výšku řádků nelze měnit
        rows.setDefaultSectionSize(36)
        self.table.itemChanged.connect(self._renamed)
        add, remove = QPushButton("Přidat styl"), QPushButton("Odebrat styl")
        add.clicked.connect(self._add)
        remove.clicked.connect(self._remove)
        buttons = QHBoxLayout()
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(buttons)
        layout.addWidget(self.table)

    def rebuild(self):
        self._building = True
        self.table.setRowCount(0)
        self.widgets = {}
        for row, style in enumerate(self.library.styles):
            self.table.insertRow(row)
            self.table.setItem(row, 0, QTableWidgetItem(style.name))
            for column, (_, key) in enumerate(COLUMNS, start=1):
                widget, holder = make_cell(self, key, lambda v, s=style, k=key: self._set(s, k, v))
                self.table.setCellWidget(row, column, holder)
                self.widgets[(id(style), key)] = widget
                show_value(key, widget, style.values[key])
        self._building = False

    def _set(self, style, key, value):
        style.values[key] = value
        show_value(key, self.widgets[(id(style), key)], value)  # např. název vybrané textury
        self.changed.emit()

    def _renamed(self, item):
        if not self._building and item.column() == 0:
            self.library.styles[item.row()].name = item.text() or "Styl"
            self.changed.emit()

    def _add(self):
        self.library.add()
        self.rebuild()
        self.changed.emit()

    def _remove(self):
        row = self.table.currentRow()
        if row < 0:
            return
        style = self.library.styles[row]
        self.library.remove(style)
        self.rebuild()
        self.removed.emit(style)