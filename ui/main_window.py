from contextlib import contextmanager
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QComboBox, QDoubleSpinBox, QFileDialog,
                               QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget)

from core import classify, depthmap, image_io
from .class_table import ClassTable
from .image_view import ImageView


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ReliefMap")
        self.resize(1200, 800)
        self.rgba = self.labels = self.colors = self.heights = None
        self.path = ""

        self.open_button = QPushButton("Otevřít obrázek…")
        self.side = QComboBox()
        self.side.addItems(["Šířka", "Výška"])
        self.size = QDoubleSpinBox()
        self.size.setRange(1, 2000)
        self.size.setValue(150)
        self.size.setSuffix(" mm")
        self.size_info = QLabel()
        self.count = QSpinBox()
        self.count.setRange(1, 32)
        self.count.setValue(4)
        self.classify_button = QPushButton("Klasifikovat")
        self.view_mode = QComboBox()
        self.view_mode.addItems(["Originál", "Skupiny"])

        top = QHBoxLayout()
        for widget in (self.open_button, self.side, self.size, self.size_info,
                       QLabel("Počet skupin"), self.count, self.classify_button,
                       QLabel("Zobrazit"), self.view_mode):
            top.addWidget(widget)
        top.addStretch()

        self.image_view, self.depth_view = ImageView(), ImageView()
        previews = QSplitter()
        previews.addWidget(self.image_view)
        previews.addWidget(self.depth_view)

        self.table = ClassTable()
        vertical = QSplitter(Qt.Vertical)
        vertical.addWidget(previews)
        vertical.addWidget(self.table)
        vertical.setSizes([520, 230])

        self.build_button = QPushButton("Vytvořit depthmapu")
        self.export_button = QPushButton("Exportovat…")
        self.result = QLabel()
        bottom = QHBoxLayout()
        bottom.addWidget(self.build_button)
        bottom.addWidget(self.result, 1)
        bottom.addWidget(self.export_button)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.addLayout(top)
        layout.addWidget(vertical, 1)
        layout.addLayout(bottom)
        self.setCentralWidget(central)

        self.open_button.clicked.connect(self.open_image)
        self.classify_button.clicked.connect(self.run_classify)
        self.build_button.clicked.connect(self.run_build)
        self.export_button.clicked.connect(self.run_export)
        self.side.currentIndexChanged.connect(self.size_changed)
        self.size.valueChanged.connect(self.size_changed)
        self.view_mode.currentIndexChanged.connect(lambda: self.update_image())
        self.table.itemSelectionChanged.connect(self.update_image)
        self.table.changed.connect(self.invalidate)
        self.update_buttons()

    @contextmanager
    def busy(self):
        """Kurzor čekání a srozumitelné hlášení chyb."""
        QApplication.setOverrideCursor(Qt.WaitCursor)
        error = None
        try:
            yield
        except Exception as e:
            error = e
        finally:
            QApplication.restoreOverrideCursor()
        if error:
            QMessageBox.warning(self, "Operace se nezdařila", str(error))

    def width_mm(self):
        h, w = self.rgba.shape[:2]
        return self.size.value() if self.side.currentIndex() == 0 else self.size.value() * w / h

    def size_changed(self):
        if self.rgba is not None:
            h, w = self.rgba.shape[:2]
            width = self.width_mm()
            self.size_info.setText(f"Tisk {width:.1f} × {width * h / w:.1f} mm")
        self.invalidate()

    def invalidate(self):
        self.heights = None
        self.depth_view.show_array(None)
        self.result.clear()
        self.update_buttons()

    def update_buttons(self):
        self.classify_button.setEnabled(self.rgba is not None)
        self.build_button.setEnabled(self.labels is not None)
        self.export_button.setEnabled(self.heights is not None)

    def update_image(self, fit=False):
        if self.rgba is None:
            return
        shown = self.rgba
        if self.view_mode.currentIndex() == 1 and self.labels is not None:
            palette = np.array([[*c, 255] for c in self.colors] + [[0, 0, 0, 0]], np.uint8)
            rows = self.table.selectionModel().selectedRows()
            if rows:  # vybraná skupina se zvýrazní
                palette[rows[0].row()] = (255, 0, 255, 255)
            shown = palette[self.labels]
        self.image_view.show_array(shown, fit)

    def open_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Otevřít obrázek", "", "Obrázky (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)")
        if not path:
            return
        with self.busy():
            self.rgba = image_io.load_rgba(path)
            self.path = path
            self.labels = self.colors = None
            self.table.set_classes([])
            self.view_mode.setCurrentIndex(0)
            self.update_image(fit=True)
            self.size_changed()

    def run_classify(self):
        with self.busy():
            self.labels, self.colors = classify.classify(self.rgba, self.count.value())
            self.table.set_classes(self.colors)
            self.view_mode.setCurrentIndex(1)
            self.update_image()
            self.invalidate()

    def run_build(self):
        with self.busy():
            px_per_mm = self.rgba.shape[1] / self.width_mm()
            self.heights = depthmap.build(self.labels, self.table.styles, px_per_mm)
            max_mm = float(self.heights.max())
            gray = self.heights / max_mm * 255 if max_mm > 0 else self.heights
            self.depth_view.show_array(gray.astype(np.uint8), fit=True)
            text = f"V eufyMake nastavte výšku {max_mm:.2f} mm."
            if max_mm > 5:
                text += " Pozor, tiskárna zvládne nejvýš 5 mm."
            self.result.setText(text)
            self.update_buttons()

    def run_export(self):
        suggested = str(Path(self.path).with_suffix(""))
        name, _ = QFileDialog.getSaveFileName(self, "Název exportu (bez přípony)", suggested)
        if not name:
            return
        if name.lower().endswith(".png"):
            name = name[:-4]
        with self.busy():
            paths = image_io.export(name, self.rgba, self.heights, self.width_mm())
            QMessageBox.information(self, "Exportováno", "\n".join(paths))
