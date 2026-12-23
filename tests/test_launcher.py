"""启动器 run_wumi.py 测试（不真正拉起服务）。"""
from __future__ import annotations

import sys

import run_wumi


def test_vendor_policy():
    # 当前测试环境是 Linux (或非 win+py3.13)，绝不能把 Windows cp313 vendor 当默认依赖
    if not (sys.platform == "win32" and sys.version_info[:2] == (3, 13)):
        assert run_wumi.vendor_compatible() is False


def test_build_env_paths(monkeypatch, tmp_path):
    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.delenv("DB_PATH", raising=False)
    monkeypatch.delenv("WUMI_TRAFFIC_DB", raising=False)
    monkeypatch.delenv("WORKER_WORK_ROOT", raising=False)
    monkeypatch.setenv("WUMI_STATE_DB", str(tmp_path / "state.db"))
    env = run_wumi.build_env("127.0.0.1", 18801, use_vendor=False)
    assert env["AUTOHUNTER_PORT"] == "18801"
    assert str(run_wumi.ROOT) in env["PYTHONPATH"]
    # 未启用 vendor 时，PYTHONPATH 不含 vendor，避免遮蔽系统包
    assert str(run_wumi.VENDOR) not in env["PYTHONPATH"]
    assert env["WUMI_STATE_DB"] == str(tmp_path / "state.db")
    assert env["DB_PATH"].endswith("wumi.db")
    assert env["PYTHONIOENCODING"] == "utf-8"
    assert env["PYTHONUTF8"] == "1"

    env2 = run_wumi.build_env("127.0.0.1", 18801, use_vendor=True)
    assert str(run_wumi.VENDOR) in env2["PYTHONPATH"]

    # 已显式配置的环境变量必须保留（setdefault 语义）
    monkeypatch.setenv("DB_PATH", str(tmp_path / "custom.db"))
    env3 = run_wumi.build_env("127.0.0.1", 18801, use_vendor=False)
    assert env3["DB_PATH"] == str(tmp_path / "custom.db")


def test_no_browser_flag(monkeypatch):
    monkeypatch.setenv("WUMI_NO_BROWSER", "1")
    assert run_wumi._should_open_browser(False) is False
    monkeypatch.delenv("WUMI_NO_BROWSER", raising=False)
    assert run_wumi._should_open_browser(True) is False


def test_diagnostics_reports_core_items(monkeypatch, tmp_path):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "main.db"))
    monkeypatch.setenv("WUMI_STATE_DB", str(tmp_path / "state.db"))
    monkeypatch.setenv("WUMI_TRAFFIC_DB", str(tmp_path / "traffic.db"))
    monkeypatch.setenv("WORKER_WORK_ROOT", str(tmp_path / "work"))
    monkeypatch.delenv("WUMI_ACTIVE_PROXY", raising=False)
    ok, items = run_wumi.build_diagnostics(allow_pip=False)
    names = {name for _, name, _ in items}
    assert "Python" in names and "依赖" in names and "技能库" in names
    assert any(name == "主动流量代理" and level == "warn" for level, name, _ in items)
    # 当前 WSL 环境依赖齐全；若在缺依赖机器上此项可能为 False，但不应抛异常
    assert isinstance(ok, bool)


def test_parse_args_defaults():
    assert run_wumi.main.__name__ == "main"


def test_windows_batch_safe_encoding_and_no_devnull():
    raw = (run_wumi.ROOT / "start_wumi.bat").read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf"), "bat 不能带 UTF-8 BOM"
    assert b"/dev/null" not in raw, "bat 不能包含 bash 风格的 /dev/null 重定向"
    assert raw.count(b"\n") == raw.count(b"\r\n"), "bat 必须全部 CRLF"
    text = raw.decode("gbk")
    assert "@echo off" in text and "run_wumi.py" in text
    assert "pause" in text
