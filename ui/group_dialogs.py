"""Dialogy s parametry způsobů tvorby skupin."""
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLineEdit,
                               QSpinBox)

from .cells import COLUMNS, make_cell, show_value


def int_spin(low, high, value, suffix=""):
    spin = QSpinBox()
    spin.setRange(low, high)
    spin.setValue(value)
    spin.setSuffix(suffix)
    return spin


class _Dialog(QDialog):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.form = QFormLayout(self)

    def add_buttons(self):
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.form.addRow(buttons)


class KMeansDialog(_Dialog):
    last = 4  # naposledy použitá hodnota

    def __init__(self, parent):
        super().__init__(parent, "Barevné skupiny (k-means)")
        self.spin = int_spin(1, 32, KMeansDialog.last)
        self.form.addRow("Počet skupin", self.spin)
        self.add_buttons()

    def count(self):
        KMeansDialog.last = self.spin.value()
        return KMeansDialog.last


class ShapesDialog(_Dialog):
    last = {"edge_threshold": 15, "tolerance": 15, "min_area": 4, "max_groups": 12, "smooth": 0}

    def __init__(self, parent, on_preview):
        """on_preview(práh, vyhlazení, zobrazit) se volá při ladění hran."""
        super().__init__(parent, "Tvary podle pixelů")
        last = ShapesDialog.last
        self.fields = {
            "edge_threshold": int_spin(1, 100, last["edge_threshold"], " ΔE"),
            "tolerance": int_spin(1, 100, last["tolerance"], " ΔE"),
            "min_area": int_spin(0, 10000, last["min_area"], " px"),
            "max_groups": int_spin(2, 64, last["max_groups"]),
            "smooth": int_spin(0, 5, last["smooth"]),
        }
        labels = {"edge_threshold": "Práh hran", "tolerance": "Tolerance barev",
                  "min_area": "Min. plocha", "max_groups": "Max. skupin", "smooth": "Vyhlazení"}
        for key, spin in self.fields.items():
            self.form.addRow(labels[key], spin)
        self.show_edges = QCheckBox("Zobrazit hrany v náhledu")
        self.form.addRow(self.show_edges)
        self.add_buttons()

        def update(*_):
            on_preview(self.fields["edge_threshold"].value(), self.fields["smooth"].value(),
                       self.show_edges.isChecked())

        self.fields["edge_threshold"].valueChanged.connect(update)
        self.fields["smooth"].valueChanged.connect(update)
        self.show_edges.toggled.connect(update)

    def params(self):
        ShapesDialog.last = {key: spin.value() for key, spin in self.fields.items()}
        return dict(ShapesDialog.last)


class NewStyleDialog(_Dialog):
    """Nový styl: název a všechny hodnoty (předvyplněné podle prvku, ze kterého vzniká)."""

    def __init__(self, parent, name, values):
        super().__init__(parent, "Nový styl")
        self.values = dict(values)
        self.widgets = {}
        self.name_edit = QLineEdit(name)
        self.form.addRow("Název", self.name_edit)

        def changed(value, key):
            self.values[key] = value
            show_value(key, self.widgets[key], value)  # např. název vybrané textury

        for label, key in COLUMNS:
            widget, holder = make_cell(self, key, lambda v, k=key: changed(v, k))
            self.widgets[key] = widget
            show_value(key, widget, self.values[key])
            self.form.addRow(label, holder)
        self.add_buttons()

    def style_name(self):
        return self.name_edit.text().strip()