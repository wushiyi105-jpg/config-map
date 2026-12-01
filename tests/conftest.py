import os
import tempfile
from pathlib import Path

os.environ.setdefault("CONFIG_MAP_DB", str(Path(tempfile.mkdtemp()) / "test.db"))
os.environ.setdefault("CONFIG_MAP_SETTINGS", str(Path(tempfile.mkdtemp()) / "settings.json"))
