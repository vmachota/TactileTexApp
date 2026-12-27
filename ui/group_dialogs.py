"""Dialogy s parametry způsobů tvorby skupin."""
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QLabel, QLineEdit, QSpinBox)

from core.raster_source import WORK_CAP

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


class SvgImportDialog(_Dialog):
    """Velikost a rozlišení, ve kterém se SVG převede na rastr."""
    last_dpi = 300

    def __init__(self, parent, width_mm, height_mm):
        super().__init__(parent, "Import SVG")
        self.ratio = height_mm / width_mm
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(1, 2000)
        self.width_spin.setDecimals(1)
        self.width_spin.setSuffix(" mm")
        self.width_spin.setValue(min(width_mm, 2000))
        self.dpi_spin = int_spin(25, 2400, SvgImportDialog.last_dpi, " dpi")
        self.info = QLabel()
        self.form.addRow("Šířka", self.width_spin)
        self.form.addRow("Rozlišení", self.dpi_spin)
        self.form.addRow(self.info)
        self.add_buttons()
        self.width_spin.valueChanged.connect(self.update_info)
        self.dpi_spin.valueChanged.connect(self.update_info)
        self.update_info()

    def pixels(self):
        width = max(1, round(self.width_spin.value() / 25.4 * self.dpi_spin.value()))
        return width, max(1, round(width * self.ratio))

    def update_info(self):
        w, h = self.pixels()
        text = (f"Výška {self.width_spin.value() * self.ratio:.1f} mm, výstup {w} × {h} px "
                f"({w * h / 1e6:.1f} Mpx)\n")
        if w * h > WORK_CAP:
            text += (f"Práce a náhledy poběží v nižším rozlišení ({WORK_CAP / 1e6:.0f} Mpx), "
                     "export se vykreslí z vektoru po pruzích.")
        else:
            text += f"Odhad paměti: asi {w * h * 12 / 1e6:.0f} MB."
        self.info.setText(text + "\nPo importu už velikost ani rozlišení nejde změnit.")

    def values(self):
        SvgImportDialog.last_dpi = self.dpi_spin.value()
        return self.width_spin.value(), self.dpi_spin.value()


class RasterImportDialog(_Dialog):
    """Fyzická velikost rastru. Počet pixelů je dán souborem, mění se jen vztah mm a dpi."""

    def __init__(self, parent, width_px, height_px, dpi):
        super().__init__(parent, "Import rastru")
        self.width_px, self.height_px = width_px, height_px
        self.width_spin, self.dpi_spin = QDoubleSpinBox(), QDoubleSpinBox()
        self.width_spin.setRange(1, 2000)
        self.width_spin.setDecimals(1)
        self.width_spin.setSuffix(" mm")
        self.dpi_spin.setRange(1, 5000)
        self.dpi_spin.setDecimals(1)
        self.dpi_spin.setSuffix(" dpi")
        self.info = QLabel()
        self.form.addRow("Šířka", self.width_spin)
        self.form.addRow("Rozlišení", self.dpi_spin)
        self.form.addRow(self.info)
        self.add_buttons()
        self.width_spin.valueChanged.connect(self.from_width)
        self.dpi_spin.valueChanged.connect(self.from_dpi)
        self.dpi_spin.setValue(dpi)

    def _set(self, spin, value):
        spin.blockSignals(True)
        spin.setValue(value)
        spin.blockSignals(False)

    def from_dpi(self, dpi):
        self._set(self.width_spin, self.width_px / dpi * 25.4)
        self._set(self.dpi_spin, self.width_px / self.width_spin.value() * 25.4)  # po případném ořezu rozsahu
        self.update_info()

    def from_width(self, width):
        self._set(self.dpi_spin, self.width_px / width * 25.4)
        self.update_info()

    def update_info(self):
        height = self.width_spin.value() * self.height_px / self.width_px
        self.info.setText(f"Obraz {self.width_px} × {self.height_px} px "
                          f"({self.width_px * self.height_px / 1e6:.1f} Mpx), výška {height:.1f} mm\n"
                          "Po importu už velikost ani rozlišení nejde změnit.")

    def width_mm(self):
        return self.width_spin.value()