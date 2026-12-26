from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QCheckBox, QProgressDialog, QComboBox, QStackedWidget, QDoubleSpinBox, QFileDialog,
                               QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget)

from core import classify, depthmap, export_svg, image_io, trace
from core.styles import StyleLibrary, StyleTree
from core.svg_source import SvgSource
from .class_table import ClassTable
from .group_dialogs import KMeansDialog, ShapesDialog
from .style_manager import StyleManager
from .image_view import ImageView
from .view3d import View3D


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("TactileTex")
        self.resize(1200, 800)
        self.fit_depth = True
        self.svg = None
        self.edge_mask = None
        self.kind = None
        self.rgba = self.labels = self.colors = self.heights = None
        self.path = ""
        self.library = StyleLibrary()
        self.version = 0          # zvýší se při každé změně nastavení
        self.job = None           # běžící výpočet: (verze, future)
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.delay = QTimer(self, singleShot=True, interval=600)
        self.poll = QTimer(self, interval=100)

        self.open_button = QPushButton("Otevřít soubor…")
        self.side = QComboBox()
        self.side.addItems(["Šířka", "Výška"])
        self.size = QDoubleSpinBox()
        self.size.setRange(1, 2000)
        self.size.setValue(150)
        self.size.setSuffix(" mm")
        self.size_info = QLabel()
        self.dpi = QSpinBox()
        self.dpi.setRange(50, 2400)
        self.dpi.setValue(300)
        self.dpi.setSuffix(" dpi")
        self.dpi_info = QLabel()
        self.kmeans_button = QPushButton("Barevné skupiny…")
        self.shapes_button = QPushButton("Tvary podle pixelů…")
        self.elements_button = QPushButton("Podle prvků SVG")
        self.appearance_button = QPushButton("Podle vzhledu SVG")
        self.colors_button = QPushButton("Podle barev SVG")
        self.view_mode = QComboBox()
        self.view_mode.addItems(["Originál", "Skupiny"])

        top = QHBoxLayout()
        for widget in (self.open_button, self.side, self.size, self.size_info,
                       self.dpi_info, self.dpi, self.kmeans_button, self.shapes_button,
                       self.elements_button, self.appearance_button, self.colors_button):
            top.addWidget(widget)
        top.addStretch()

        self.image_view, self.depth_view = ImageView(), ImageView()
        previews = QSplitter()
        self.view3d = View3D()
        self.depth_stack = QStackedWidget()
        self.depth_stack.addWidget(self.depth_view)
        self.depth_stack.addWidget(self.view3d)
        self.sync = QCheckBox("Synchronizovat s obrázkem")
        self.deselect = QPushButton("Zrušit výběr skupiny")
        self.deselect.setEnabled(False)
        self.depth_mode = QComboBox()
        self.depth_mode.addItems(["2D depthmapa", "3D pohled"])
        previews.addWidget(self.panel(self.image_view, self.view_mode, self.deselect))
        previews.addWidget(self.panel(self.depth_stack, self.depth_mode, self.sync))
        previews.setSizes([600, 600])

        self.table = ClassTable(self.library)
        self.styles_view = StyleManager(self.library)
        self.bottom_stack = QStackedWidget()
        self.bottom_stack.addWidget(self.table)
        self.bottom_stack.addWidget(self.styles_view)
        self.bottom_mode = QComboBox()
        self.bottom_mode.addItems(["Skupiny", "Styly"])
        vertical = QSplitter(Qt.Vertical)
        vertical.addWidget(previews)
        vertical.addWidget(self.panel(self.bottom_stack, self.bottom_mode))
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
        self.kmeans_button.clicked.connect(self.groups_kmeans)
        self.shapes_button.clicked.connect(self.groups_shapes)
        self.elements_button.clicked.connect(self.groups_elements)
        self.appearance_button.clicked.connect(self.groups_appearance)
        self.colors_button.clicked.connect(self.groups_colors)
        self.build_button.clicked.connect(self.run_build)
        self.export_button.clicked.connect(self.run_export)
        self.side.currentIndexChanged.connect(self.size_changed)
        self.size.valueChanged.connect(self.size_changed)
        self.view_mode.currentIndexChanged.connect(lambda: self.update_image())
        self.table.itemSelectionChanged.connect(self.update_image)
        self.table.changed.connect(self.invalidate)
        self.bottom_mode.currentIndexChanged.connect(self.bottom_stack.setCurrentIndex)
        self.bottom_mode.currentIndexChanged.connect(
            lambda i: self.styles_view.rebuild() if i == 1 else None)  # nové styly z tabulky skupin
        self.styles_view.changed.connect(self.styles_changed)
        self.styles_view.removed.connect(self.style_removed)
        self.depth_mode.currentIndexChanged.connect(self.depth_stack.setCurrentIndex)
        self.depth_mode.currentIndexChanged.connect(lambda i: self.sync.setVisible(i == 0))
        self.deselect.clicked.connect(self.table.clearSelection)
        self.table.itemSelectionChanged.connect(
            lambda: self.deselect.setEnabled(self.table.selectionModel().hasSelection()))
        self.image_view.view_changed.connect(
            lambda: self.sync_views(self.image_view, self.depth_view))
        self.depth_view.view_changed.connect(
            lambda: self.sync_views(self.depth_view, self.image_view))
        self.sync.toggled.connect(
            lambda on: on and self.sync_views(self.image_view, self.depth_view))
        self.delay.timeout.connect(self.run_build)
        self.poll.timeout.connect(self.check_build)
        self.auto.toggled.connect(self.schedule)
        self.dpi.valueChanged.connect(self.update_info)
        self.set_mode(None)
        self.update_buttons()

    def panel(self, content, *controls):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        for control in controls:
            row.addWidget(control)
        row.addStretch()
        layout.addLayout(row)
        layout.addWidget(content, 1)
        return widget

    def sync_views(self, source, target):
        """Přenese přiblížení a polohu z jednoho náhledu na druhý."""
        if self.sync.isChecked() and source.has_image() and target.has_image():
            target.set_state(source.get_state())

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

    def set_mode(self, kind):
        """Typ souboru: None, "raster" nebo "svg"."""
        self.kind = kind
        self.dpi.setVisible(kind == "svg")
        self.dpi_info.setVisible(kind is not None)
        self.update_buttons()

    def update_info(self):
        if self.rgba is None:
            return
        width = self.width_mm()
        if self.svg:
            ratio = self.svg.height_mm / self.svg.width_mm
            px = round(width / 25.4 * self.dpi.value())
            self.dpi_info.setText(f"Export {px} × {round(px * ratio)} px")
        else:
            h, w = self.rgba.shape[:2]
            ratio = h / w
            self.dpi_info.setText(f"Rozlišení {w / width * 25.4:.0f} dpi")
        self.size_info.setText(f"Tisk {width:.1f} × {width * ratio:.1f} mm")

    def size_changed(self):
        self.update_info()
        self.invalidate()

    def invalidate(self):
        self.version += 1
        self.heights = None
        self.result.setText("Depthmapa není aktuální." if self.labels is not None else "")
        self.update_buttons()
        self.schedule()

    def update_buttons(self):
        self.kmeans_button.setEnabled(self.kind == "raster")
        self.shapes_button.setEnabled(self.kind == "raster")
        self.elements_button.setEnabled(self.kind == "svg")
        self.appearance_button.setEnabled(self.kind == "svg")
        self.colors_button.setEnabled(self.kind == "svg")
        self.build_button.setEnabled(self.labels is not None)
        self.export_button.setEnabled(self.heights is not None)

    def update_image(self, fit=False):
        if self.rgba is None:
            return
        shown = self.rgba
        if self.view_mode.currentIndex() == 1 and self.labels is not None:
            palette = np.array([[*c, 255] for c in self.colors] + [[0, 0, 0, 0]], np.uint8)
            for leaf_id in self.table.selected_leaf_ids():  # vybrané prvky se zvýrazní
                palette[leaf_id] = (255, 0, 255, 255)
            shown = palette[self.labels]
        if self.edge_mask is not None and self.edge_mask.shape == shown.shape[:2]:
            shown = shown.copy()
            shown[self.edge_mask] = (255, 0, 0, 255)
        self.image_view.show_array(shown, fit)

    def open_image(self):
        if not self.confirm_reset():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Otevřít soubor", "",
            "Obrázky a SVG (*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.svg)")
        if not path:
            return
        with self.busy():
            if path.lower().endswith(".svg"):
                self.load_svg(path)
            else:
                self.load_raster(path)

    def reset_source(self, kind):
        self.labels = self.colors = None
        self.table.set_tree(None)
        self.clear_depth()
        self.view_mode.setCurrentIndex(0)
        self.set_mode(kind)

    def load_raster(self, path):
        self.rgba, dpi = image_io.load_rgba(path)
        self.svg, self.path = None, path
        self.reset_source("raster")
        if dpi:  # velikost z DPI uloženého v souboru, lze přepsat
            self.side.setCurrentIndex(0)
            self.size.setValue(self.rgba.shape[1] / dpi * 25.4)
        self.update_image(fit=True)
        self.size_changed()

    def load_svg(self, path):
        svg = SvgSource(path)
        self.rgba, self.svg, self.path = svg.preview(1600), svg, path
        self.reset_source("svg")
        self.side.setCurrentIndex(0)
        self.size.setValue(svg.width_mm)
        self.update_image(fit=True)
        self.size_changed()

    def apply_groups(self, labels, colors, tree):
        self.labels, self.colors = labels, colors
        self.table.set_tree(tree, colors)
        self.clear_depth()
        self.view_mode.setCurrentIndex(1)
        self.update_image()
        self.invalidate()

    def groups_kmeans(self):
        dialog = KMeansDialog(self)
        if dialog.exec() and self.confirm_reset():
            with self.busy():
                labels, colors = classify.classify(self.rgba, dialog.count())
                self.apply_groups(labels, colors, StyleTree.flat(len(colors)))

    def groups_shapes(self):
        dialog = ShapesDialog(self, self.preview_edges)
        accepted = dialog.exec()
        self.edge_mask = None  # po zavření dialogu zmizí náhled hran
        self.update_image()
        if accepted and self.confirm_reset():
            with self.busy():
                labels, colors = trace.classify_regions(self.rgba, **dialog.params())
                self.apply_groups(labels, colors, StyleTree.flat(len(colors)))

    def preview_edges(self, threshold, smooth, show):
        """Hranové pixely v náhledu při nastavování prahu."""
        self.edge_mask = None
        if show:
            with self.busy():
                self.edge_mask = trace.edges(self.rgba, threshold, smooth)[1]
        self.update_image()

    def groups_colors(self):
        if not self.confirm_reset():
            return
        with self.busy():
            labels, colors = self.svg.groups_colors(self.rgba)
            self.apply_groups(labels, colors, StyleTree.flat(len(colors)))

    def styles_changed(self):
        """Změna ve správci stylů se projeví ve skupinách i v depthmapě."""
        self.table.refresh()
        self.invalidate()

    def style_removed(self, style):
        if self.table.tree:
            for node in self.table.tree.root.walk():
                if node.style_ref is style:
                    node.style_ref = None
        self.styles_changed()

    def groups_svg(self, method):
        if not self.confirm_reset():
            return
        with self.busy():
            labels, colors = method(self.rgba)
            self.svg.tree.reset_values()  # strom může pocházet z dřívějšího použití
            self.apply_groups(labels, colors, self.svg.tree)

    def groups_elements(self):
        self.groups_svg(self.svg.groups_elements)

    def groups_appearance(self):
        self.groups_svg(self.svg.groups_appearance)

    def run_build(self):
        """Spustí výpočet na pozadí, okno zůstane ovladatelné."""
        if self.labels is None:
            return
        self.delay.stop()
        px_per_mm = self.rgba.shape[1] / self.width_mm()
        future = self.executor.submit(depthmap.build, self.labels,
                                      self.table.styles(), px_per_mm)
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
            self.sync_views(self.image_view, self.depth_view)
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
            if self.svg:
                paths = self.export_vector(name)
            else:
                paths = image_io.export(name, self.rgba, self.heights, self.width_mm())
            if paths:
                QMessageBox.information(self, "Exportováno", "\n".join(paths))

    def export_vector(self, name):
        """Rasterizace SVG po pruzích v zadaném rozlišení."""
        dpi, width = self.dpi.value(), self.width_mm()
        px = round(width / 25.4 * dpi)
        total = px * round(px * self.svg.height_mm / self.svg.width_mm)
        if total > 50_000_000 and QMessageBox.question(
                self, "Velký export",
                f"Výstup bude mít {total / 1e6:.0f} mil. bodů a bude chvíli trvat. "
                "Pokračovat?") != QMessageBox.Yes:
            return None
        dialog = QProgressDialog("Exportuji…", "Zrušit", 0, 1000, self)
        dialog.setWindowModality(Qt.WindowModal)
        dialog.setMinimumDuration(0)

        def progress(fraction):
            dialog.setValue(int(fraction * 1000))
            QApplication.processEvents()
            return not dialog.wasCanceled()

        try:
            return export_svg.export(self.svg, self.table.styles(), width, dpi, name, progress)
        finally:
            dialog.close()