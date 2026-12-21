from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QStackedWidget, QDoubleSpinBox, QFileDialog,
                               QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget)

from core import classify, depthmap, image_io
from .class_table import ClassTable
from .image_view import ImageView
from .view3d import View3D


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ReliefMap")
        self.resize(1200, 800)
        self.fit_depth = True
        self.rgba = self.labels = self.colors = self.heights = None
        self.path = ""
        self.version = 0          # zvýší se při každé změně nastavení
        self.job = None           # běžící výpočet: (verze, future)
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.delay = QTimer(self, singleShot=True, interval=600)
        self.poll = QTimer(self, interval=100)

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
                       QLabel("Počet skupin"), self.count, self.classify_button):
            top.addWidget(widget)
        top.addStretch()

        self.image_view, self.depth_view = ImageView(), ImageView()
        previews = QSplitter()
        self.view3d = View3D()
        self.depth_stack = QStackedWidget()
        self.depth_stack.addWidget(self.depth_view)
        self.depth_stack.addWidget(self.view3d)
        self.depth_mode = QComboBox()
        self.depth_mode.addItems(["2D depthmapa", "3D pohled"])
        previews.addWidget(self.panel(self.view_mode, self.image_view))
        previews.addWidget(self.panel(self.depth_mode, self.depth_stack))
        previews.setSizes([600, 600])

        self.table = ClassTable()
        vertical = QSplitter(Qt.Vertical)
        vertical.addWidget(previews)
        vertical.addWidget(self.table)
        vertical.setSizes([520, 230])

        self.build_button = QPushButton("Vytvořit depthmapu")
        self.export_button = QPushButton("Exportovat…")
        self.result = QLabel()
        self.auto = QCheckBox("Generovat po změně")
        bottom = QHBoxLayout()
        bottom.addWidget(self.build_button)
        bottom.addWidget(self.auto)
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
        self.depth_mode.currentIndexChanged.connect(self.depth_stack.setCurrentIndex)
        self.delay.timeout.connect(self.run_build)
        self.poll.timeout.connect(self.check_build)
        self.auto.toggled.connect(self.schedule)
        self.update_buttons()

    def panel(self, selector, content):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(selector, 0, Qt.AlignLeft)
        layout.addWidget(content, 1)
        return widget

    def confirm_reset(self):
        if not self.table.has_settings():
            return True
        answer = QMessageBox.question(
            self, "Ztráta nastavení",
            "Nastavené hodnoty skupin se ztratí. Chcete pokračovat?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return answer == QMessageBox.Yes

    def schedule(self):
        if self.auto.isChecked() and self.labels is not None and self.heights is None:
            self.delay.start()

    def clear_depth(self):
        self.depth_view.show_array(None)
        self.view3d.clear()
        self.fit_depth = True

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
        self.version += 1
        self.heights = None
        self.result.setText("Depthmapa není aktuální." if self.labels is not None else "")
        self.update_buttons()
        self.schedule()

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
        if not self.confirm_reset():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Otevřít obrázek", "", "Obrázky (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)")
        if not path:
            return
        with self.busy():
            self.rgba = image_io.load_rgba(path)
            self.path = path
            self.labels = self.colors = None
            self.table.set_classes([])
            self.clear_depth()
            self.view_mode.setCurrentIndex(0)
            self.update_image(fit=True)
            self.size_changed()

    def run_classify(self):
        if not self.confirm_reset():
            return
        with self.busy():
            self.labels, self.colors = classify.classify(self.rgba, self.count.value())
            self.table.set_classes(self.colors)
            self.clear_depth()
            self.view_mode.setCurrentIndex(1)
            self.update_image()
            self.invalidate()

    def run_build(self):
        """Spustí výpočet na pozadí, okno zůstane ovladatelné."""
        if self.labels is None:
            return
        self.delay.stop()
        px_per_mm = self.rgba.shape[1] / self.width_mm()
        future = self.executor.submit(depthmap.build, self.labels,
                                      deepcopy(self.table.styles), px_per_mm)
        self.job = (self.version, future)
        self.result.setText("Počítám…")
        self.poll.start()

    def check_build(self):
        version, future = self.job
        if not future.done():
            return
        self.poll.stop()
        if version != self.version:  # mezitím se změnilo nastavení
            self.result.setText("Depthmapa není aktuální.")
            self.schedule()
            return
        with self.busy():
            self.heights = future.result()
            max_mm = float(self.heights.max())
            gray = self.heights / max_mm * 255 if max_mm > 0 else self.heights
            self.depth_view.show_array(gray.astype(np.uint8), fit=self.fit_depth)
            self.fit_depth = False
            self.view3d.set_data(self.heights, self.rgba, self.width_mm())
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
