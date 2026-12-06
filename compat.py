"""Small Qt5/Qt6 and QGIS 3/4 enum compatibility helpers."""
from qgis.PyQt.QtCore import Qt, QIODevice
from qgis.PyQt.QtWidgets import QAbstractItemView, QFileDialog, QMessageBox


def enum_value(owner, scope_name, member_name):
    scope = getattr(owner, scope_name, None)
    if scope is not None and hasattr(scope, member_name):
        return getattr(scope, member_name)
    return getattr(owner, member_name)


DOCK_LEFT = enum_value(Qt, "DockWidgetArea", "LeftDockWidgetArea")
DOCK_RIGHT = enum_value(Qt, "DockWidgetArea", "RightDockWidgetArea")
SERIAL_READ_ONLY = enum_value(QIODevice, "OpenModeFlag", "ReadOnly")
SELECT_ROWS = enum_value(QAbstractItemView, "SelectionBehavior", "SelectRows")
NO_EDIT_TRIGGERS = enum_value(QAbstractItemView, "EditTrigger", "NoEditTriggers")
EDIT_TRIGGERS = (enum_value(QAbstractItemView, "EditTrigger", "DoubleClicked")
                 | enum_value(QAbstractItemView, "EditTrigger", "EditKeyPressed"))
ITEM_IS_EDITABLE = enum_value(Qt, "ItemFlag", "ItemIsEditable")
FILE_ACCEPT_SAVE = enum_value(QFileDialog, "AcceptMode", "AcceptSave")
FILE_ANY_FILE = enum_value(QFileDialog, "FileMode", "AnyFile")
FILE_DONT_CONFIRM_OVERWRITE = enum_value(QFileDialog, "Option", "DontConfirmOverwrite")
MESSAGE_YES = enum_value(QMessageBox, "StandardButton", "Yes")
MESSAGE_NO = enum_value(QMessageBox, "StandardButton", "No")

try:
    from qgis.PyQt.QtCore import QT_VERSION_STR
except ImportError:
    QT_VERSION_STR = "5.0.0"

if int(QT_VERSION_STR.split(".", 1)[0]) >= 6:
    from qgis.PyQt.QtCore import QMetaType
    FIELD_DOUBLE = QMetaType.Type.Double
    FIELD_INT = QMetaType.Type.Int
    FIELD_STRING = QMetaType.Type.QString
else:
    from qgis.PyQt.QtCore import QVariant
    FIELD_DOUBLE = QVariant.Double
    FIELD_INT = QVariant.Int
    FIELD_STRING = QVariant.String

try:
    from qgis.core import Qgis
    GEOMETRY_POINT = Qgis.GeometryType.Point
except (ImportError, AttributeError):
    from qgis.core import QgsWkbTypes
    geometry_scope = getattr(QgsWkbTypes, "GeometryType", None)
    GEOMETRY_POINT = getattr(geometry_scope, "Point", None)
    if GEOMETRY_POINT is None:
        GEOMETRY_POINT = getattr(QgsWkbTypes, "PointGeometry")

from qgis.core import QgsVectorFileWriter
from qgis.gui import QgsVertexMarker

WRITER_NO_ERROR = enum_value(QgsVectorFileWriter, "WriterError", "NoError")
MARKER_ICON_CROSS = enum_value(QgsVertexMarker, "IconType", "ICON_CROSS")
