"""3D náhled depthmapy (PyQtGraph / OpenGL)."""
import cv2
import numpy as np
import pyqtgraph.opengl as gl
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel,
                               QMessageBox, QVBoxLayout, QWidget)

WARN_POINTS = 3_000_000


class View3D(QWidget):
    def __init__(self):
        super().__init__()
        self.data = None      # (výšky v mm, obrázek, šířka v mm)
        self.mesh = None
        self.dirty = False
        self.new_camera = True

        self.quality = QComboBox()
        for percent in (25, 50, 75, 100):
            self.quality.addItem(f"{percent} %", percent / 100)
        self.coloring = QComboBox()
        self.coloring.addItems(["Obrázek", "Reliéf"])
        self.exaggeration = QDoubleSpinBox()
        self.exaggeration.setRange(1, 20)
        self.exaggeration.setSuffix("×")
        self.exaggeration.setKeyboardTracking(False)
        self.info = QLabel()

        bar = QHBoxLayout()
        for widget in (QLabel("Kvalita"), self.quality, QLabel("Obarvení"), self.coloring,
                       QLabel("Převýšení"), self.exaggeration, self.info):
            bar.addWidget(widget)
        bar.addStretch()
        self.view = gl.GLViewWidget()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(bar)
        layout.addWidget(self.view, 1)

        self.quality.currentIndexChanged.connect(self.refresh)
        self.coloring.currentIndexChanged.connect(self.refresh)
        self.exaggeration.valueChanged.connect(self.refresh)

    def set_data(self, heights, rgba, width_mm):
        self.data = (heights, rgba, width_mm)
        self.refresh()

    def clear(self):
        self.data = None
        self.new_camera = True
        self.info.clear()
        if self.mesh is not None:
            self.view.removeItem(self.mesh)
            self.mesh = None

    def showEvent(self, event):
        super().showEvent(event)
        if self.dirty:
            self.refresh()

    def refresh(self):
        # síť se počítá, jen když je 3D pohled vidět
        self.dirty = not self.isVisible()
        if self.dirty or self.data is None:
            return
        heights, rgba, width_mm = self.data
        full_h, full_w = heights.shape
        scale = self.quality.currentData()
        w, h = max(2, round(full_w * scale)), max(2, round(full_h * scale))
        if w * h > WARN_POINTS and QMessageBox.question(
                self, "Náročný náhled",
                f"Náhled bude mít {w * h / 1e6:.1f} mil. bodů a může být pomalý "
                "nebo spadnout na nedostatek paměti. Pokračovat?") != QMessageBox.Yes:
            self.quality.setCurrentIndex(0)
            if self.quality.currentData() != scale:
                return
        try:
            self._build(heights, rgba, width_mm, w, h)
            self.info.setText(f"{w} × {h} bodů")
        except MemoryError:
            self.info.setText("Nedostatek paměti, snižte kvalitu.")

    @staticmethod
    def _light(z, step_x, step_y):
        """Jas bodů při světle shora, zleva zezadu (jako stínovaný reliéf map)."""
        slope_y, slope_x = np.gradient(z, step_y, step_x)
        normal = np.dstack([-slope_x, slope_y, np.ones_like(z)])
        normal /= np.linalg.norm(normal, axis=2, keepdims=True)
        light = np.array([-0.5, 0.5, 0.7], np.float32)
        light /= np.linalg.norm(light)
        brightness = 0.4 + 0.75 * np.clip(normal @ light, 0, 1)
        return np.clip(brightness, 0, 1).reshape(-1, 1).astype(np.float32)

    def _build(self, heights, rgba, width_mm, w, h):
        height_mm = width_mm * heights.shape[0] / heights.shape[1]
        z = cv2.resize(heights, (w, h), interpolation=cv2.INTER_AREA)
        x, y = np.meshgrid(np.linspace(-width_mm / 2, width_mm / 2, w, dtype=np.float32),
                           np.linspace(height_mm / 2, -height_mm / 2, h, dtype=np.float32))
        vertexes = np.dstack([x, y, z * self.exaggeration.value()]).reshape(-1, 3)

        index = np.arange(w * h, dtype=np.uint32).reshape(h, w)
        a, b = index[:-1, :-1].ravel(), index[:-1, 1:].ravel()
        c, d = index[1:, :-1].ravel(), index[1:, 1:].ravel()
        faces = np.concatenate([np.stack([a, c, b], 1), np.stack([b, c, d], 1)])

        colors = np.ones((h * w, 4), np.float32)
        if self.coloring.currentIndex() == 0:
            small = cv2.resize(rgba, (w, h), interpolation=cv2.INTER_AREA) / np.float32(255)
            alpha = small[..., 3:]
            colors[:, :3] = (small[..., :3] * alpha + 1 - alpha).reshape(-1, 3)
        else:
            colors[:, :3] = 0.75

        colors[:, :3] *= self._light(z * self.exaggeration.value(),
                                     width_mm / (w - 1), height_mm / (h - 1))

        mesh = gl.GLMeshItem(vertexes=vertexes, faces=faces, vertexColors=colors,
                             shader=None, computeNormals=False)
        if self.mesh is not None:
            self.view.removeItem(self.mesh)
        self.mesh = mesh
        self.view.addItem(mesh)
        if self.new_camera:
            self.view.setCameraPosition(distance=1.6 * max(width_mm, height_mm),
                                        elevation=55, azimuth=-90)
            self.new_camera = False