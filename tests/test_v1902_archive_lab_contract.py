import tempfile
import unittest
from pathlib import Path
from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app
from acceptance.sql_archive_lab import exercise


class ArchiveLabContract(unittest.TestCase):
    def test_same_authorization_scenario_demo(self):
        with tempfile.TemporaryDirectory() as td:
            app = create_app(AppSettings(mode="demo"), DemoDataStore(), SecurityStateStore(Path(td)/"state.json"))
            exercise(app, "Admin@2026")
