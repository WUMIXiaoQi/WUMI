"""pytest 全局隔离：所有测试使用临时目录里的独立 SQLite，绝不碰真实 data/。"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_TMP = Path(tempfile.mkdtemp(prefix="wumi_pytest_"))
os.environ.setdefault("DB_PATH", str(_TMP / "main.db"))
os.environ.setdefault("WUMI_STATE_DB", str(_TMP / "state.db"))
os.environ.setdefault("WUMI_TRAFFIC_DB", str(_TMP / "traffic.db"))
os.environ.setdefault("WORKER_WORK_ROOT", str(_TMP / "work"))
os.environ.setdefault("AUTOHUNTER_RESTORE_ON_STARTUP", "0")
os.environ.pop("AUTOHUNTER_API_TOKEN", None)
os.environ.pop("AUTOHUNTER_READ_TOKEN", None)
os.environ.pop("AUTOHUNTER_OBSERVER_TOKEN", None)


@pytest.fixture
def tmp_dir():
    import shutil
    p = Path(tempfile.mkdtemp(prefix="wumi_case_"))
    try:
        yield p
    finally:
        shutil.rmtree(p, ignore_errors=True)
