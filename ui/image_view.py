"""Náhled s přibližováním (kolečko) a posunem (tažení)."""
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView


class ImageView(QGraphicsView):
    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setRenderHint(QPainter.SmoothPixmapTransform)

    def show_array(self, array, fit=False):
        self.scene().clear()
        if array is None:
            return
        array = np.ascontiguousarray(array)
        h, w = array.shape[:2]
        fmt = QImage.Format_Grayscale8 if array.ndim == 2 else QImage.Format_RGBA8888
        image = QImage(array.data, w, h, array.strides[0], fmt).copy()
        self.scene().addPixmap(QPixmap.fromImage(image))
        self.scene().setSceneRect(0, 0, w, h)
        if fit:
            self.resetTransform()
            self.fitInView(self.scene().sceneRect(), Qt.KeepAspectRatio)

    def wheelEvent(self, event):
        factor = 1.2 if event.angleDelta().y() > 0 else 1 / 1.2
        self.scale(factor, factor)
