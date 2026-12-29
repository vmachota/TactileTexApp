"""Společné buňky tabulky skupin a správce stylů."""
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QValidator
from PySide6.QtWidgets import (QCheckBox, QComboBox, QSpinBox, QDoubleSpinBox, QFileDialog, QHBoxLayout, QPushButton,
                               QWidget)

OPERATIONS = [("Základ", "base"), ("Přičíst", "add"), ("Odečíst", "subtract"), ("Ignorovat", "ignore")]
COLUMNS = [("Operace", "operation"), ("Výška výplně (mm)", "height_mm"), ("Výška obrysu (mm)", "stroke_height_mm"),
           ("Textura", "texture_path"), ("Výška textury (mm)", "texture_height_mm"),
           ("Šířka vzoru (mm)", "pattern_size_mm"), ("Natočení (°)", "angle"),
           ("Invertovat", "invert"), ("Textura i na obrys", "stroke_texture")]
CHECKS = ("invert", "stroke_texture")
SPINS = {"height_mm": (0, 5, 0.1), "stroke_height_mm": (0, 5, 0.1), "texture_height_mm": (0, 5, 0.1),
         "pattern_size_mm": (0.5, 200, 0.5), "angle": (-180, 180, 15)}
TINT = {"own": "", "style": "color: #5aa0ff;"}  # vlastní = normálně, ze stylu = modře, jinak šedě
GRAY = "color: gray;"


class NoWheel:
    """Kolečko myši mění hodnotu jen v rozkliknutém poli; jinak se posouvá okolní seznam."""

    def __init__(self, *args):
        super().__init__(*args)
        self.setFocusPolicy(Qt.StrongFocus)

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class Combo(NoWheel, QComboBox):
    pass


class Spin(NoWheel, QSpinBox):
    pass


class DoubleSpin(NoWheel, QDoubleSpinBox):
    pass


class ValueSpin(NoWheel, QDoubleSpinBox):
    """Číselné pole, které jde vyprázdnit; signál cleared = smazání hodnoty."""
    cleared = Signal()

    def __init__(self):
        super().__init__()
        self._emptied = False
        self.lineEdit().textEdited.connect(lambda text: setattr(self, "_emptied", not text.strip()))
        self.editingFinished.connect(self._finished)

    def validate(self, text, pos):
        if not text.strip():
            return QValidator.Intermediate, text, pos
        return super().validate(text, pos)

    def _finished(self):
        if self._emptied:
            self._emptied = False
            self.cleared.emit()


def make_cell(parent, key, on_change, on_clear=None):
    """Vrátí (widget s hodnotou, widget vkládaný do buňky).
    on_change dostane novou hodnotu, on_clear se volá při smazání hodnoty (návrat k dědění)."""
    if key in SPINS:
        low, high, step = SPINS[key]
        widget = ValueSpin()
        widget.setRange(low, high)
        widget.setSingleStep(step)
        widget.setKeyboardTracking(False)
        widget.valueChanged.connect(on_change)
        if on_clear:
            widget.cleared.connect(on_clear)
            widget.setToolTip("Smazáním hodnoty se převezme od nadřazené skupiny")
        return widget, widget
    if key == "operation":
        widget = Combo()
        for text, data in OPERATIONS:
            widget.addItem(text, data)
        widget.setToolTip("Základ = výška podle zvoleného režimu základu, přičíst / odečíst = k základu se "
                          "přičte / odečte výška (výsledek nejméně 0), ignorovat = prvek se nepočítá")
        widget.currentIndexChanged.connect(lambda i: on_change(widget.itemData(i)))
        return widget, widget
    if key in CHECKS:
        widget = QCheckBox()
        widget.toggled.connect(on_change)
        return widget, widget
    holder, choose, remove = QWidget(), QPushButton(), QPushButton("✕")
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(choose)
    layout.addWidget(remove)
    remove.setFixedWidth(28)
    remove.setToolTip("Smazat texturu (převzít od nadřazené skupiny)" if on_clear else "Bez textury")

    def pick(_=False):
        path, _filter = QFileDialog.getOpenFileName(
            parent, "Vyberte texturu", "", "Textury (*.png *.jpg *.jpeg *.svg)")
        if path:
            on_change(path)

    choose.clicked.connect(pick)
    remove.clicked.connect(lambda _=False: on_clear() if on_clear else on_change(""))
    return choose, holder


def show_value(key, widget, value, source="own", enabled=True):
    """Nastaví hodnotu bez vyvolání signálu; barva podle původu hodnoty."""
    widget.blockSignals(True)
    if key == "texture_path":
        widget.setText(Path(value).name if value else "Vybrat…")
        widget.setToolTip(value)
    elif key in CHECKS:
        widget.setChecked(value)
    elif key == "operation":
        widget.setCurrentIndex(max(0, widget.findData(value)))
    elif abs(widget.value() - value) > 1e-9:
        widget.setValue(value)
    widget.blockSignals(False)
    widget.setStyleSheet(TINT.get(source, GRAY))
    (widget.parent() if key == "texture_path" else widget).setEnabled(enabled)