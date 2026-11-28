"""Plugin lifecycle for QNSS."""
import os
from qgis.PyQt.QtGui import QIcon
try:
    from qgis.PyQt.QtGui import QAction
except ImportError:  # QAction was in QtWidgets with Qt5 / QGIS 3
    from qgis.PyQt.QtWidgets import QAction
from .compat import DOCK_RIGHT
from .dock import SurveyDock


class QNSSPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self.dock = None

    def initGui(self):
        icon_path = os.path.join(os.path.dirname(__file__), "icon.png")
        self.action = QAction(QIcon(icon_path), "QNSS", self.iface.mainWindow())
        self.action.triggered.connect(self.show_dock)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu("QNSS", self.action)

    def show_dock(self):
        if self.dock is None:
            self.dock = SurveyDock(self.iface)
            self.iface.addDockWidget(DOCK_RIGHT, self.dock)
            self.dock.destroyed.connect(self._dock_destroyed)
        self.dock.show()
        self.dock.raise_()

    def _dock_destroyed(self, *_):
        self.dock = None

    def unload(self):
        if self.dock:
            self.dock.shutdown()
            self.dock.close()
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None
        if self.action:
            self.iface.removePluginMenu("QNSS", self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action = None
