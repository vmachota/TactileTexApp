"""Náhled s přibližováním (kolečko) a posunem (tažení).
Souřadnice scény jsou pixely výstupu; přehledový obraz je roztažený na celou plochu
a nad ním může ležet detail viditelné oblasti."""
import numpy as np
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QImage, QPainter, QPixmap, QTransform
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView

MARGIN = 0.5  # okraj jako podíl delší strany obrázku


class ImageView(QGraphicsView):
    view_changed = Signal()  # uživatel změnil přiblížení nebo posun

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self._syncing = False
        self._image_rect = None
        self._detail = None

    @staticmethod
    def _pixmap(array):
        array = np.ascontiguousarray(array)
        h, w = array.shape[:2]
        fmt = QImage.Format_Grayscale8 if array.ndim == 2 else QImage.Format_RGBA8888
        return QPixmap.fromImage(QImage(array.data, w, h, array.strides[0], fmt).copy())

    def show_array(self, array, size=None, fit=False):
        """Přehledový obraz, roztažený na rozměr size = (šířka, výška) v pixelech výstupu."""
        self.scene().clear()
        self._detail = None
        if array is None:
            self._image_rect = None
            return
        h, w = array.shape[:2]
        width, height = size or (w, h)
        item = self.scene().addPixmap(self._pixmap(array))
        item.setTransform(QTransform.fromScale(width / w, height / h))
        rect = QRectF(0, 0, width, height)
        margin = max(width, height) * MARGIN  # volný prostor kolem obrázku při posunu
        self.scene().setSceneRect(rect.adjusted(-margin, -margin, margin, margin))
        self._image_rect = rect
        if fit:
            self.resetTransform()
            self.fitInView(rect, Qt.KeepAspectRatio)

    def show_detail(self, array, x0, y0, sx, sy):
        """Detail jako obraz zmenšený měřítky sx, sy, jehož levý horní roh je (x0, y0) v jeho mřížce."""
        self.clear_detail()
        item = self.scene().addPixmap(self._pixmap(array))
        item.setPos(x0 / sx, y0 / sy)
        item.setTransform(QTransform.fromScale(1 / sx, 1 / sy))
        item.setZValue(1)
        self._detail = item

    def clear_detail(self):
        if self._detail is not None:
            self.scene().removeItem(self._detail)
            self._detail = None

    def has_image(self):
        return self._image_rect is not None

    def visible(self):
        """(viditelná část obrázku jako QRectF v pixelech výstupu nebo None, přiblížení =
        pixelů obrazovky na pixel výstupu)."""
        if self._image_rect is None:
            return None, 1.0
        rect = self.mapToScene(self.viewport().rect()).boundingRect().intersected(self._image_rect)
        return (rect if not rect.isEmpty() else None), self.transform().m11()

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