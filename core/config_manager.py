import json
import logging
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

logger = logging.getLogger("ConfigManager")


class ConfigHandler(FileSystemEventHandler):
    def __init__(self, manager):
        self.manager = manager

    def on_modified(self, event):
        if event.src_path.endswith("config.json"):
            self.manager.reload()


class ConfigManager:
    def __init__(self, filepath: str):
        self.filepath = filepath
        self._data = {}
        self.reload()
        self.observer = Observer()
        self.observer.schedule(ConfigHandler(self), path=".", recursive=False)
        self.observer.start()

    def reload(self):
        try:
            with open(self.filepath, 'r') as f:
                self._data = json.load(f)
        except Exception as e:
            logger.error(f"Config reload failed: {e}")

    def get(self, key, default=None):
        return self._data.get(key, default)
