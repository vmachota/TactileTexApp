"""Náhled s přibližováním (kolečko) a posunem (tažení)."""
import numpy as np
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView


MARGIN = 0.05  # okraj jako podíl delší strany obrázku


class ImageView(QGraphicsView):
    view_changed = Signal()  # uživatel změnil přiblížení nebo posun

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self._syncing = False

    def show_array(self, array, fit=False):
        self.scene().clear()
        if array is None:
            return
        array = np.ascontiguousarray(array)
        h, w = array.shape[:2]
        fmt = QImage.Format_Grayscale8 if array.ndim == 2 else QImage.Format_RGBA8888
        image = QImage(array.data, w, h, array.strides[0], fmt).copy()
        self.scene().addPixmap(QPixmap.fromImage(image))
        image_rect = QRectF(0, 0, w, h)
        margin = max(w, h) * MARGIN  # volný prostor kolem obrázku při posunu
        self.scene().setSceneRect(image_rect.adjusted(-margin, -margin, margin, margin))
        if fit:
            self.resetTransform()
            self.fitInView(image_rect, Qt.KeepAspectRatio)

    def has_image(self):
        return bool(self.scene().items())

    def get_state(self):
        """Přiblížení a střed pohledu ve scéně."""
        return self.transform(), self.mapToScene(self.viewport().rect().center())

    def set_state(self, state):
        transform, center = state
        self._syncing = True
        self.setTransform(transform)
        self.centerOn(center)
        self._syncing = False

    def _notify(self):
        if not self._syncing:
            self.view_changed.emit()

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self._notify()

    def wheelEvent(self, event):
        factor = 1.2 if event.angleDelta().y() > 0 else 1 / 1.2
        self.scale(factor, factor)
        self._notify()