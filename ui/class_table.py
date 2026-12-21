"""Tabulka skupin a jejich parametrů."""
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QDoubleSpinBox, QFileDialog, QHBoxLayout,
                               QHeaderView, QPushButton, QTableWidget,
                               QTableWidgetItem, QWidget)

from core.depthmap import ClassStyle


class ClassTable(QTableWidget):
    changed = Signal()

    def __init__(self):
        super().__init__(0, 7)
        self.setHorizontalHeaderLabels(["Skupina", "Výška (mm)", "Textura",
                                        "Výška textury (mm)", "Šířka vzoru (mm)",
                                        "Natočení (°)", "Invertovat"])
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.setSelectionBehavior(QTableWidget.SelectRows)
        self.styles = []

    def has_settings(self):
        return any(style != ClassStyle() for style in self.styles)

    def set_classes(self, colors):
        self.styles = [ClassStyle() for _ in colors]
        self.setRowCount(len(colors))
        for row, (color, style) in enumerate(zip(colors, self.styles)):
            item = QTableWidgetItem(str(row + 1))
            background = QColor(*map(int, color))
            item.setBackground(background)
            item.setForeground(QColor("black" if background.lightness() > 127 else "white"))
            self.setItem(row, 0, item)
            self.setCellWidget(row, 1, self._spin(style, "height_mm", 0, 5, 0.1))
            self.setCellWidget(row, 2, self._texture(style))
            self.setCellWidget(row, 3, self._spin(style, "texture_height_mm", 0, 5, 0.1))
            self.setCellWidget(row, 4, self._spin(style, "pattern_size_mm", 0.5, 200, 0.5))
            self.setCellWidget(row, 5, self._spin(style, "angle", -180, 180, 15))
            box = QCheckBox()
            box.toggled.connect(lambda value, s=style: self._set(s, "invert", value))
            self.setCellWidget(row, 6, box)

    def _set(self, style, name, value):
        setattr(style, name, value)
        self.changed.emit()

    def _spin(self, style, name, low, high, step):
        spin = QDoubleSpinBox()
        spin.setRange(low, high)
        spin.setSingleStep(step)
        spin.setValue(getattr(style, name))
        spin.valueChanged.connect(lambda value: self._set(style, name, value))
        return spin

    def _texture(self, style):
        box = QWidget()
        layout = QHBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        choose, remove = QPushButton("Vybrat…"), QPushButton("✕")
        remove.setFixedWidth(28)
        remove.setToolTip("Odebrat texturu")
        layout.addWidget(choose)
        layout.addWidget(remove)

        def assign(path):
            choose.setText(Path(path).name if path else "Vybrat…")
            choose.setToolTip(path)
            self._set(style, "texture_path", path)

        def pick():
            path, _ = QFileDialog.getOpenFileName(
                self, "Vyberte texturu", "", "Textury (*.png *.jpg *.jpeg *.svg)")
            if path:
                assign(path)

        choose.clicked.connect(pick)
        remove.clicked.connect(lambda: assign(""))
        return box
