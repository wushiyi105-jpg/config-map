import os
import tempfile
from pathlib import Path

os.environ.setdefault("CONFIG_MAP_DB", str(Path(tempfile.mkdtemp()) / "test.db"))
