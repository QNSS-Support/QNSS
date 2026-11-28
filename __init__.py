def classFactory(iface):
    from .plugin import QNSSPlugin
    return QNSSPlugin(iface)
