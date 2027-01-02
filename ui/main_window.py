import time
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
from core.detail import render_detail
from core.raster_source import RasterSource, subsample
from core.styles import StyleLibrary, StyleTree
from core.svg_source import SvgSource
from .cells import Combo, DoubleSpin
from .class_table import ClassTable
from .group_dialogs import KMeansDialog, RasterImportDialog, ShapesDialog, SvgImportDialog
from .style_manager import StyleManager
from .image_view import ImageView
from .view3d import View3D


OVERVIEW_PX = 1500       # delší strana přehledového obrazu
MAX_DETAIL_PX = 16_000_000  # nejvýš bodů jednoho detailu


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("TactileTex")
        self.resize(1200, 800)
        self.fit_depth = True
        self.svg = None
        self.source = None        # RasterSource: rastr, ze kterého se zobrazuje (u SVG pracovní rastr)
        self.source_ids = None    # u SVG rastry vrstev (číslo prvku stromu v každém pixelu)
        self.stack = None         # vrstvy skupin přehledového obrazu (u SVG)
        self.export_dims = None   # rozměr výstupu v pixelech
        self.edge_mask = None
        self.kind = None
        self._loading = False
        self.detail = None        # detail viditelné oblasti: (rgba, skupiny, výšky, x0, y0, sx, sy)
        self.detail_job = None
        self.shown_size = None    # rozměr výstupu, pro který jsou náhledy
        self.max_height = 0.0
        self.rgba = self.labels = self.colors = self.heights = None
        self.path = ""
        self.library = StyleLibrary()
        self.version = 0          # zvýší se při každé změně nastavení
        self.job = None           # běžící výpočet: (verze, future)
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.delay = QTimer(self, singleShot=True, interval=600)
        self.poll = QTimer(self, interval=100)
        self.detail_timer = QTimer(self, singleShot=True, interval=200)
        self.detail_poll = QTimer(self, interval=100)
        self.detail_executor = ThreadPoolExecutor(max_workers=1)

        self.open_button = QPushButton("Otevřít soubor…")
        self.side = Combo()
        self.side.addItems(["Šířka", "Výška"])
        self.size = DoubleSpin()
        self.size.setRange(1, 2000)
        self.size.setValue(150)
        self.size.setSuffix(" mm")
        self.size_info = QLabel()
        for widget in (self.side, self.size):  # velikost se nastavuje jen při importu
            widget.setEnabled(False)
            widget.setToolTip("Velikost a rozlišení se nastavují při importu a pak už nejdou změnit.")
        self.dpi_info = QLabel()
        self.quality = Combo()
        for percent in (25, 50, 75, 100):
            self.quality.addItem(f"{percent} %", percent / 100)
        self.quality.setCurrentIndex(3)
        self.quality.setToolTip("Nejvyšší rozlišení náhledů vůči rozlišení výstupu. Export je vždy v plné kvalitě.")
        self.kmeans_button = QPushButton("Barevné skupiny…")
        self.shapes_button = QPushButton("Tvary podle pixelů…")
        self.elements_button = QPushButton("Podle prvků SVG")
        self.appearance_button = QPushButton("Podle vzhledu SVG")
        self.colors_button = QPushButton("Podle barev SVG")
        self.view_mode = Combo()
        self.view_mode.addItems(["Originál", "Skupiny"])

        top = QHBoxLayout()
        for widget in (self.open_button, self.side, self.size, self.size_info,
                       self.dpi_info, QLabel("Kvalita náhledu"), self.quality,
                       self.kmeans_button, self.shapes_button,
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
        self.depth_mode = Combo()
        self.depth_mode.addItems(["2D depthmapa", "3D pohled"])
        previews.addWidget(self.panel(self.image_view, self.view_mode, self.deselect))
        previews.addWidget(self.panel(self.depth_stack, self.depth_mode, self.sync))
        previews.setSizes([600, 600])

        self.table = ClassTable(self.library)
        self.styles_view = StyleManager(self.library)
        self.bottom_stack = QStackedWidget()
        self.bottom_stack.addWidget(self.table)
        self.bottom_stack.addWidget(self.styles_view)
        self.bottom_mode = Combo()
        self.base_mode = Combo()
        self.base_mode.addItem("Viditelný prvek", "visible")
        self.base_mode.addItem("Nejvyšší výška", "highest")
        self.base_mode.setToolTip("Jak se určí základ výšky tam, kde se překrývá víc prvků se základem")
        self.edit_buttons = []
        for text, tip, action in (
                ("Seskupit", "Vybrané řádky vloží do nové skupiny", lambda: self.table.group_selected()),
                ("Rozpustit", "Vybranou skupinu zruší, její obsah zůstane", lambda: self.table.dissolve_selected()),
                ("Nahoru", "Posune vybrané řádky o řádek výš", lambda: self.table.move_selected(1)),
                ("Dolů", "Posune vybrané řádky o řádek níž", lambda: self.table.move_selected(-1)),
                ("Přesunout do…", "Přesune vybrané řádky do jiné skupiny", lambda: self.table.move_selected_into())):
            button = QPushButton(text)
            button.setToolTip(tip + ". Jde jen o třídění, výška se tím nemění.")
            button.clicked.connect(lambda _=False, a=action: a())
            self.edit_buttons.append(button)
        self.bottom_mode.addItems(["Skupiny", "Styly"])
        vertical = QSplitter(Qt.Vertical)
        vertical.addWidget(previews)
        vertical.addWidget(self.panel(self.bottom_stack, self.bottom_mode, QLabel("Základ výšky"), self.base_mode,
                                              *self.edit_buttons))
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
        self.table.itemSelectionChanged.connect(self.selection_changed)
        self.table.changed.connect(self.invalidate)
        self.bottom_mode.currentIndexChanged.connect(self.bottom_stack.setCurrentIndex)
        self.base_mode.currentIndexChanged.connect(lambda: self.invalidate())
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
        self.quality.currentIndexChanged.connect(lambda: self.rebuild_preview())
        self.detail_timer.timeout.connect(self.request_detail)
        self.detail_poll.timeout.connect(self.check_detail)
        self.image_view.view_changed.connect(self.detail_timer.start)
        self.depth_view.view_changed.connect(self.detail_timer.start)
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
        value = self.size.value()
        return value if self.side.currentIndex() == 0 else value * self.source.width_mm / self.source.height_mm

    def export_size(self):
        """Rozměr výstupu v pixelech (u SVG zvolený při importu)."""
        return self.export_dims

    def set_mode(self, kind):
        """Typ souboru: None, "raster" nebo "svg"."""
        self.kind = kind
        self.dpi_info.setVisible(kind is not None)
        self.update_buttons()

    def update_info(self):
        if self.source is None:
            return
        width = self.width_mm()
        w, h = self.export_size()
        self.dpi_info.setText(f"Rozlišení {w / width * 25.4:.0f} dpi")
        self.size_info.setText(f"Tisk {width:.1f} × {width * h / w:.1f} mm")

    def size_changed(self):
        self.update_info()
        self.invalidate()

    def set_default_quality(self):
        """Větší soubory se zobrazí ve nižší kvalitě, ať se nenačítají dlouho."""
        w, h = self.export_size()
        self.quality.blockSignals(True)
        self.quality.setCurrentIndex(3 if w * h <= 4_000_000 else 1 if w * h <= 16_000_000 else 0)
        self.quality.blockSignals(False)

    def overview_size(self):
        """Přehledový obraz: celý soubor v malém rozlišení (nejvýš podle kvality)."""
        w, h = self.export_size()
        scale = min(1.0, self.quality.currentData(), OVERVIEW_PX / max(w, h))
        return max(1, round(w * scale)), max(1, round(h * scale))

    def rebuild_preview(self, fit=False):
        """Překreslí přehledový obraz; detail se dopočítá podle viditelné oblasti."""
        if self.source is None or self._loading:
            return
        size = self.export_size()
        fit = fit or size != self.shown_size  # souřadnice se změnily
        with self.busy():
            width, height = self.overview_size()
            self.rgba, labels = self.source.region(width, height, 0, 0, width, height,
                                                   self.labels is not None)
            if self.labels is not None:
                self.labels = labels
            self.stack = self.source.stack_region(width, height, 0, 0, width, height)
            self.shown_size, self.detail = size, None
            self.update_image(fit)
            self.depth_view.show_array(None)  # depthmapa se dopočítá znovu
            self.fit_depth = fit
            self.invalidate()
            self.detail_timer.start()

    def request_detail(self):
        """Dopočítá viditelnou oblast v rozlišení obrazovky (nejvýš podle kvality) na pozadí."""
        rect, zoom = self.image_view.visible()
        if self.source is None or self.rgba is None or rect is None or self.edge_mask is not None:
            return self.clear_detail()
        w, h = self.export_size()
        overview = self.rgba.shape[1] / w
        scale = min(1.0 if zoom >= 1 else 1 / 2 ** int(np.floor(np.log2(1 / zoom))),
                    self.quality.currentData(), self.source.width_px / w)
        while True:  # příliš velký detail se zmenšuje
            ws, hs = max(1, round(w * scale)), max(1, round(h * scale))
            sx, sy = ws / w, hs / h
            mx, my = rect.width() * 0.3, rect.height() * 0.3  # rezerva kolem viditelné oblasti
            x0, x1 = max(0, int((rect.left() - mx) * sx)), min(ws, int(np.ceil((rect.right() + mx) * sx)))
            y0, y1 = max(0, int((rect.top() - my) * sy)), min(hs, int(np.ceil((rect.bottom() + my) * sy)))
            if (x1 - x0) * (y1 - y0) <= MAX_DETAIL_PX or scale <= overview:
                break
            scale /= 2
        if scale <= overview * 1.5 or x1 <= x0 or y1 <= y0:  # přehledový obraz stačí
            return self.clear_detail()
        grouped = self.labels is not None
        future = self.detail_executor.submit(
            render_detail, self.source, (ws, hs), (x0, y0, x1, y1),
            self.table.styles() if grouped else [], w / self.width_mm() * sx, grouped,
            self.base_mode.currentData())
        self.detail_job = (self.version, future, (x0, y0, sx, sy))
        self.detail_poll.start()

    def check_detail(self):
        version, future, region = self.detail_job
        if not future.done():
            return
        self.detail_poll.stop()
        if version != self.version:  # mezitím se změnilo nastavení, dopočítá se znovu
            return
        try:
            rgba, labels, heights, stack = future.result()
        except Exception:  # detail je jen doplněk, chyba se nehlásí
            return
        self.detail = (rgba, labels, heights, stack, *region)
        self.show_detail_layers()

    def clear_detail(self):
        self.detail = None
        self.image_view.clear_detail()
        self.depth_view.clear_detail()

    def show_detail_layers(self):
        """Vykreslí uložený detail přes přehledový obraz (obraz i depthmapu)."""
        if self.detail is None or self.edge_mask is not None:
            self.image_view.clear_detail()
            self.depth_view.clear_detail()
            return
        rgba, labels, heights, stack, x0, y0, sx, sy = self.detail
        self.image_view.show_detail(self.compose(rgba, labels), x0, y0, sx, sy)
        if heights is not None and self.heights is not None and self.max_height > 0:
            self.depth_view.show_detail(self.depth_image(heights, stack if stack else [labels]), x0, y0, sx, sy)
        else:
            self.depth_view.clear_detail()

    def invalidate(self):
        self.version += 1
        self.heights = None
        if self.detail:  # výšky detailu už neplatí
            self.detail = (*self.detail[:2], None, *self.detail[3:])
        self.result.setText("Depthmapa není aktuální." if self.labels is not None else "")
        self.update_buttons()
        self.schedule()

    def update_buttons(self):
        image = self.svg is not None and self.svg.mode != "colors" and self.selected_image() is not None
        self.kmeans_button.setEnabled(self.kind == "raster" or image)  # u SVG pro vybraný obrázek
        self.shapes_button.setEnabled(self.kind == "raster" or image)
        self.elements_button.setEnabled(self.kind == "svg")
        self.appearance_button.setEnabled(self.kind == "svg")
        self.colors_button.setEnabled(self.kind == "svg")
        self.build_button.setEnabled(self.labels is not None)
        self.export_button.setEnabled(self.heights is not None)

    def compose(self, rgba, labels):
        """Obraz podle volby Originál / Skupiny (výběr v tabulce se zvýrazní)."""
        if self.view_mode.currentIndex() == 1 and labels is not None:
            palette = np.array([[*c, 255] for c in self.colors] + [[0, 0, 0, 0]], np.uint8)
            selected = self.table.selected_leaf_ids()
            for leaf_id in selected:
                palette[leaf_id] = (255, 0, 255, 255)
            shown = palette[labels]
            if self.svg and self.svg.mode != "colors":  # vložené obrázky se ukazují v původních barvách
                images = [i for i in self.svg.image_ids() if i not in selected]
                if images:
                    mask = np.isin(labels, images)
                    shown[mask] = rgba[mask]
            return shown
        return rgba

    def update_image(self, fit=False):
        if self.rgba is None:
            return
        shown = self.compose(self.rgba, self.labels)
        if self.edge_mask is not None and self.edge_mask.shape == shown.shape[:2]:
            shown = shown.copy()
            shown[self.edge_mask] = (255, 0, 0, 255)
        self.image_view.show_array(shown, self.export_size(), fit)
        self.show_detail_layers()

    def open_image(self):
        if not self.confirm_reset():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Otevřít soubor", "",
            "Obrázky a SVG (*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.svg)")
        if not path:
            return
        if path.lower().endswith(".svg"):
            self.load_svg(path)  # sám řeší dialog, průběh i chyby
        else:
            self.load_raster(path)

    def reset_source(self, kind):
        self.labels = self.colors = None
        self.detail = self.shown_size = self.stack = None
        self.table.set_tree(None)
        self.clear_depth()
        self.view_mode.setCurrentIndex(0)
        self.set_mode(kind)

    def load_raster(self, path):
        loaded = []
        with self.busy():
            loaded.append(image_io.load_rgba(path))
        if not loaded:
            return
        rgba, dpi = loaded[0]
        dialog = RasterImportDialog(self, rgba.shape[1], rgba.shape[0], dpi or 300)
        if not dialog.exec():
            return
        with self.busy():
            self._loading = True
            try:
                self.source, self.svg, self.path, self.rgba = RasterSource(rgba), None, path, None
                self.export_dims = (rgba.shape[1], rgba.shape[0])
                self.reset_source("raster")
                self.side.setCurrentIndex(0)
                self.size.setValue(dialog.width_mm())
                self.set_default_quality()
            finally:
                self._loading = False
            self.rebuild_preview(fit=True)

    def load_svg(self, path):
        try:
            svg = SvgSource(path)
        except Exception as error:
            QMessageBox.warning(self, "Operace se nezdařila", str(error))
            return
        dialog = SvgImportDialog(self, svg.width_mm, svg.height_mm, self.benchmark(svg))
        if not dialog.exec():
            return
        width_mm, _ = dialog.values()
        w, h = dialog.pixels()
        rasters = self.run_import(svg, *dialog.work_size())
        if rasters is None:
            return
        self.report_images(svg, rasters)
        self._loading = True
        try:
            self.source, self.svg, self.path, self.rgba = RasterSource(rasters[0]), svg, path, None
            self.source_ids, self.export_dims = rasters[1], (w, h)
            self.reset_source("svg")
            self.side.setCurrentIndex(0)
            self.size.setValue(width_mm)
            self.set_default_quality()
        finally:
            self._loading = False
        self.rebuild_preview(fit=True)

    def benchmark(self, svg):
        """Orientační doba vykreslení jednoho megapixelu na tomto počítači (měří se malý vzorek)."""
        width = 800
        height = max(1, round(width * svg.height_mm / svg.width_mm))
        start = time.perf_counter()
        with self.busy():
            svg.rasters(width, height)
        return (time.perf_counter() - start) / (width * height / 1e6)

    def run_import(self, svg, width, height):
        """Vykreslí SVG do rastrů (barvy a prvky) s oknem průběhu; vrací (rgba, ids) nebo None."""
        progress = QProgressDialog("Importuji SVG, vykreslování může chvíli trvat…", "", 0, 0, self)
        progress.setCancelButton(None)
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        progress.show()
        future = self.executor.submit(self.svg_rasters, svg, width, height)
        while not future.done():
            QApplication.processEvents()
            time.sleep(0.05)
        progress.close()
        try:
            return future.result()
        except Exception as error:
            QMessageBox.warning(self, "Operace se nezdařila", str(error))
            return None

    @staticmethod
    def svg_rasters(svg, width, height):
        return svg.rasters(width, height)

    def apply_raster_groups(self, labels, colors, tree=None, stack=None, lookup=None, zrank=None):
        """Skupiny z klasifikace v plném rozlišení; náhled je z nich odvozený."""
        self.source.set_labels(labels)
        self.source.set_stack(stack, lookup, zrank)
        width, height = self.overview_size()
        self.stack = self.source.stack_region(width, height, 0, 0, width, height)
        overview = self.source.region(width, height, 0, 0, width, height, True)[1]
        self.apply_groups(overview, colors, tree or StyleTree.flat(len(colors)))

    def apply_groups(self, labels, colors, tree):
        self.labels, self.colors, self.detail = labels, colors, None
        self.table.set_tree(tree, colors)
        self.clear_depth()
        self.view_mode.setCurrentIndex(1)
        self.update_image()
        self.invalidate()
        self.detail_timer.start()

    def groups_kmeans(self):
        dialog = KMeansDialog(self)
        if not dialog.exec():
            return
        if self.svg:
            self.classify_image(lambda crop: classify.classify(crop, dialog.count()))
        elif self.confirm_reset():
            with self.busy():
                self.apply_raster_groups(*classify.classify(self.source.rgba, dialog.count()))

    def groups_shapes(self):
        dialog = ShapesDialog(self, self.preview_edges)
        accepted = dialog.exec()
        self.edge_mask = None  # po zavření dialogu zmizí náhled hran
        self.update_image()
        if not accepted:
            return
        if self.svg:
            self.classify_image(lambda crop: trace.classify_regions(crop, **dialog.params()))
        elif self.confirm_reset():
            with self.busy():
                self.apply_raster_groups(*trace.classify_regions(self.source.rgba, **dialog.params()))

    def selected_image(self):
        """Vybraný obrázek v SVG (jediný vybraný řádek, který je vložený obrázek) nebo None."""
        nodes = self.table.selected_nodes()
        return nodes[0] if len(nodes) == 1 and nodes[0].image else None

    def classify_image(self, method):
        """Rozdělí vybraný obrázek v SVG do skupin; skupiny vzniknou pod jeho řádkem."""
        node = self.selected_image()
        if node is None:
            return
        source = self.source
        groups = [node.fill_id] + [i for child in node.children for i in child.ids()]
        elements = np.flatnonzero(np.isin(source.lookup, groups))  # čísla prvků, které patří obrázku
        image_element = int(np.flatnonzero(source.lookup == node.fill_id)[0])
        mask = np.zeros(source.rgba.shape[:2], bool)
        for layer in source.stack:
            mask |= np.isin(layer, elements)
        if not mask.any():
            QMessageBox.information(self, "Obrázek", "Obrázek není vidět, nelze ho rozdělit.")
            return
        rows, columns = np.flatnonzero(mask.any(axis=1)), np.flatnonzero(mask.any(axis=0))
        y0, y1, x0, x1 = rows[0], rows[-1] + 1, columns[0], columns[-1] + 1
        crop = source.rgba[y0:y1, x0:x1].copy()
        crop[~mask[y0:y1, x0:x1], 3] = 0  # mimo obrázek se neklasifikuje
        with self.busy():
            sub, colors = method(crop)
            tree = self.svg.tree
            node.children = []  # dřívější skupiny obrázku zanikají (jejich čísla zůstanou nepoužitá)
            first_group = len(tree.leaves)
            for i in range(len(colors)):
                tree.add(f"Skupina {i + 1}", node, fill=True)
            first_element = source.add_elements(np.arange(first_group, first_group + len(colors)),
                                                int(source.zrank[image_element]))
            new_element = np.where(sub >= 0, sub + first_element, image_element)
            new_group = np.where(sub >= 0, sub + first_group, node.fill_id)
            stack = source.stack
            for k, layer in enumerate(stack):  # původní rastry z importu se nemění, upravený se zkopíruje
                inside = np.isin(layer[y0:y1, x0:x1], elements)
                if inside.any():
                    layer = layer.copy()
                    layer[y0:y1, x0:x1][inside] = new_element[inside]
                    stack[k] = layer
            labels = source.labels.copy()
            inside = np.isin(labels[y0:y1, x0:x1], groups)
            labels[y0:y1, x0:x1][inside] = new_group[inside]
            self.svg.classified = True
            self.apply_raster_groups(labels, list(self.colors) + list(colors), tree, stack,
                                     source.lookup, source.zrank)

    def depth_image(self, heights, layers):
        """Depthmapa ve šedi; vybrané skupiny jsou zvýrazněné (i když je zakrývá jiná vrstva)."""
        gray = np.clip(heights / self.max_height * 255, 0, 255).astype(np.uint8) if self.max_height > 0 \
            else np.zeros(heights.shape, np.uint8)
        selected = list(self.table.selected_leaf_ids())
        if not selected or not layers:
            return gray
        mask = np.zeros(gray.shape, bool)
        group_of = self.source.lookup if self.stack else None  # vrstvy obsahují čísla prvků
        for layer in layers:
            mask |= np.isin(layer if group_of is None else np.append(group_of, -1)[layer], selected)
        out = np.dstack([gray, gray, gray, np.full_like(gray, 255)])
        out[mask, :3] = (out[mask, :3] * 0.5 + np.array([255, 0, 255]) * 0.5).astype(np.uint8)
        return out

    def show_depth(self, fit=False):
        if self.heights is None:
            return
        layers = self.stack if self.stack else [self.labels]
        self.depth_view.show_array(self.depth_image(self.heights, layers), self.export_size(), fit)
        self.show_detail_layers()

    def selection_changed(self):
        self.update_image()
        self.show_depth()
        self.update_buttons()

    def report_images(self, svg, rasters):
        """Upozorní na obrázky, které se nepodařilo vykreslit nebo najít."""
        problems = [f"{name} ({href or 'vložený obrázek'})" for name, href in svg.broken_images(*rasters)]
        if problems or svg.missing_images:
            text = ""
            if problems:
                text += "Tyto obrázky se nepodařilo vykreslit:\n" + "\n".join(problems) + "\n\n"
            if svg.missing_images:
                text += "Nenalezené soubory:\n" + "\n".join(svg.missing_images) + "\n\n"
            QMessageBox.information(self, "Obrázky v SVG", text + "Podporované jsou PNG, JPEG, GIF a WebP, "
                                    "vložené do SVG nebo uložené vedle něj.")

    def preview_edges(self, threshold, smooth, show):
        """Hranové pixely v náhledu při nastavování prahu."""
        self.edge_mask = None
        if show:
            with self.busy():
                mask = trace.edges(self.source.rgba, threshold, smooth)[1]
                self.edge_mask = subsample(mask, *self.rgba.shape[:2])
        self.update_image()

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

    def groups_svg(self, mode):
        """Skupiny SVG z hotových rastrů (prvky, vzhled nebo barvy), bez dalšího vykreslování."""
        if not self.confirm_reset():
            return
        with self.busy():
            labels, colors, stack = self.svg.group_labels(mode, self.source.rgba, self.source_ids)
            self.svg.tree.reset_values()  # strom může pocházet z dřívějšího použití
            tree = StyleTree.flat(len(colors)) if mode == "colors" else self.svg.tree
            self.apply_raster_groups(labels, colors, tree, stack, self.svg.lookup, self.svg.zrank)

    def groups_elements(self):
        self.groups_svg("elements")

    def groups_appearance(self):
        self.groups_svg("appearance")

    def groups_colors(self):
        self.groups_svg("colors")

    def run_build(self):
        """Spustí výpočet na pozadí, okno zůstane ovladatelné."""
        if self.labels is None:
            return
        self.delay.stop()
        px_per_mm = self.rgba.shape[1] / self.width_mm()
        future = self.executor.submit(depthmap.build, self.stack if self.stack else self.labels,
                                      self.table.styles(), px_per_mm, 0, 0, self.base_mode.currentData(),
                                      self.source.lookup, self.source.zrank)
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
            self.max_height = max_mm
            self.show_depth(self.fit_depth)
            self.fit_depth = False
            self.sync_views(self.image_view, self.depth_view)
            self.detail_timer.start()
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
            paths = self.export_strips(name)
            if paths:
                QMessageBox.information(self, "Exportováno", "\n".join(paths))

    def export_source(self):
        """Pracovní rastr, pokud má rozlišení výstupu; jinak se SVG vykresluje z vektoru po pruzích."""
        if self.svg and self.export_dims != (self.source.width_px, self.source.height_px):
            return self.svg
        return self.source

    def export_strips(self, name):
        """Export v plné kvalitě po pruzích; na kvalitě náhledů nezávisí."""
        width = self.width_mm()
        w, h = self.export_size()
        dpi = w / width * 25.4
        source = self.export_source()
        if source is self.svg and self.svg.classified:
            QMessageBox.information(self, "Export z vektoru", "Rozdělení obrázků do skupin se při exportu z vektoru "
                                    "po pruzích nepoužije, obrázek se bere jako jeden prvek.")
        if w * h > 50_000_000 and QMessageBox.question(
                self, "Velký export",
                f"Výstup bude mít {w * h / 1e6:.0f} mil. bodů a bude chvíli trvat. "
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
            return export_svg.export(source, self.table.styles(), width, dpi, name, progress,
                                     self.base_mode.currentData())
        finally:
            dialog.close()