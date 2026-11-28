"""Language selection and message lookup for German and English UI text."""
import json
import os

from qgis.PyQt.QtCore import QLocale, QSettings


class Translator:
    def __init__(self):
        locale = QSettings().value("locale/userLocale", QLocale.system().name())
        self.language = str(locale or "de").replace("-", "_").split("_", 1)[0].lower()
        if self.language not in ("de", "en"):
            self.language = "en"
        path = os.path.join(os.path.dirname(__file__), "i18n", f"{self.language}.json")
        fallback = os.path.join(os.path.dirname(__file__), "i18n", "de.json")
        self.messages = self._read(path)
        if self.language != "de":
            defaults = self._read(fallback)
            defaults.update(self.messages)
            self.messages = defaults

    @staticmethod
    def _read(path):
        try:
            with open(path, "r", encoding="utf-8") as translation_file:
                data = json.load(translation_file)
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def __call__(self, key, **values):
        message = self.messages.get(key, key)
        return message.format(**values) if values else message
