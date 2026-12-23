#!/usr/bin/env python3
"""WUMI 5.2 特别版 跨平台启动器。

特点：
- 不把 vendor/ 无条件塞进 PYTHONPATH（旧启动器会用 Windows cp313 的 vendor
  覆盖掉系统里正确的包，换一个 Python 版本就直接 import 崩）。
- 先尝试系统 Python 依赖；只有「Windows + Python 3.13」才启用随包 vendor；
  仍缺依赖时自动 pip install -r requirements.txt（可用 --no-pip 关闭）。
- 固定本地数据/状态/流量库路径，自动创建 data/work/logs。
- 端口已有 WUMI 在跑时直接打开页面；日志同时输出到终端和 logs/wumi.log。

用法：
  python run_wumi.py                 # 启动并打开浏览器
  python run_wumi.py --no-browser    # 只启动
  python run_wumi.py --check         # 只做环境体检
  python run_wumi.py --port 18800 --host 127.0.0.1
"""
from __future__ import annotations

import argparse
import importlib
import os
import platform
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
VENDOR = ROOT / "vendor"
LOG_DIR = ROOT / "logs"
LOG_FILE = LOG_DIR / "wumi.log"

# 应用运行所需的核心模块（python-multipart 兼容新旧包名）
_CORE_MODULES = (
    "fastapi", "uvicorn", "httpx", "pydantic", "sqlalchemy", "aiosqlite",
    "openai", "greenlet", "websockets",
)
_MULTIPART_CANDIDATES = ("python_multipart", "multipart")


def vendor_compatible() -> bool:
    """随包 vendor 只包含 Windows amd64 / CPython 3.13 的原生扩展。"""
    if sys.platform != "win32" or sys.version_info[:2] != (3, 13):
        return False
    return any((VENDOR / "greenlet").glob("_greenlet.cp313-win_amd64.pyd"))


def probe_deps() -> list[str]:
    """返回缺失/导入失败的依赖说明；空列表表示依赖就绪。"""
    problems: list[str] = []
    for name in _CORE_MODULES:
        try:
            importlib.import_module(name)
        except Exception as exc:  # noqa: BLE001 - 要把真实 import 错误展示给用户
            problems.append(f"{name}: {type(exc).__name__}: {exc}")
    mp_ok = False
    for name in _MULTIPART_CANDIDATES:
        try:
            importlib.import_module(name)
            mp_ok = True
            break
        except Exception:
            continue
    if not mp_ok:
        problems.append("python-multipart: 未安装（multipart / python_multipart 都导入失败）")
    return problems


def _add_vendor() -> None:
    vendor = str(VENDOR)
    if VENDOR.is_dir() and vendor not in sys.path:
        # 放在项目根之后、site-packages 之前：仅补齐缺失/坏掉的包
        sys.path.insert(1, vendor)
    importlib.invalidate_caches()


def ensure_dependencies(*, allow_pip: bool = True) -> tuple[bool, list[str], bool]:
    """确保依赖可用。返回 (是否就绪, 问题列表, 是否启用了 vendor)。"""
    problems = probe_deps()
    if not problems:
        return True, [], False

    if vendor_compatible():
        _add_vendor()
        problems = probe_deps()
        if not problems:
            return True, [], True

    if not allow_pip:
        return False, problems, False

    print("[WUMI] 系统依赖不完整，尝试执行 pip install -r requirements.txt ...")
    req = ROOT / "requirements.txt"
    try:
        rc = subprocess.call([sys.executable, "-m", "pip", "install", "-r", str(req)])
    except Exception as exc:  # noqa: BLE001
        print(f"[WUMI] 无法执行 pip: {exc}")
        rc = 1
    if rc != 0:
        print("[WUMI] pip 安装失败。可手动执行：")
        print(f'       "{sys.executable}" -m pip install -r "{req}"')
        return False, problems, vendor_compatible()

    # pip 安装后重新探测
    importlib.invalidate_caches()
    problems = probe_deps()
    if problems and vendor_compatible():
        _add_vendor()
        problems = probe_deps()
    return (not problems), problems, vendor_compatible()


def build_env(host: str, port: int, *, use_vendor: bool) -> dict[str, str]:
    env = os.environ.copy()
    env.setdefault("PYTHONUNBUFFERED", "1")
    # 子进程统一 UTF-8 输出：Windows 默认 cp936 会让 tee 到 logs/wumi.log 的中文变乱码
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("DB_PATH", str(ROOT / "data" / "wumi.db"))
    env.setdefault("WUMI_STATE_DB", str(ROOT / "data" / "wumi_state.db"))
    env.setdefault("WUMI_TRAFFIC_DB", str(ROOT / "data" / "wumi_traffic.db"))
    env.setdefault("WORKER_WORK_ROOT", str(ROOT / "work"))
    env["AUTOHUNTER_HOST"] = host
    env["AUTOHUNTER_PORT"] = str(port)
    # 子进程需要知道项目根；只有确实启用 vendor 时才把 vendor 加进 PYTHONPATH
    parts = [str(ROOT)]
    if use_vendor:
        parts.append(str(VENDOR))
    old_pp = env.get("PYTHONPATH", "")
    if old_pp:
        parts.append(old_pp)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    return env


def ensure_dirs() -> list[str]:
    errors: list[str] = []
    for name in ("data", "work", "logs"):
        p = ROOT / name
        try:
            p.mkdir(parents=True, exist_ok=True)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{p}: {exc}")
    return errors


def _local_host(host: str) -> str:
    if host in ("0.0.0.0", "::", ""):
        return "127.0.0.1"
    return host


def health_ok(host: str, port: int, timeout: float = 1.5) -> bool:
    url = f"http://{_local_host(host)}:{port}/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310 - 本机健康检查
            if resp.status != 200:
                return False
            body = resp.read(200).decode("utf-8", "replace").lower()
            return "ok" in body
    except Exception:
        return False


def port_in_use(host: str, port: int) -> bool:
    probe_host = _local_host(host)
    try:
        with socket.create_connection((probe_host, port), timeout=0.8):
            return True
    except OSError:
        return False


def _should_open_browser(no_browser: bool) -> bool:
    if no_browser:
        return False
    if os.environ.get("WUMI_NO_BROWSER", "").lower() in {"1", "true", "yes", "on"}:
        return False
    if sys.platform.startswith("win") or sys.platform == "darwin":
        return True
    # Linux / WSL：只有有图形显示时才尝试打开
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _browser_worker(url: str, host: str, port: int) -> None:
    deadline = time.time() + 40
    while time.time() < deadline:
        if health_ok(host, port, timeout=1.0):
            try:
                webbrowser.open(url)
            except Exception:
                pass
            return
        time.sleep(0.5)


def _print_report(title: str, items: list[tuple[str, str, str]]) -> None:
    print(f"\n== {title} ==")
    for level, name, detail in items:
        mark = {"ok": "[OK]  ", "warn": "[WARN]", "error": "[ERR] "}.get(level, "[INFO]")
        print(f"{mark} {name}: {detail}")


def build_diagnostics(allow_pip: bool = False) -> tuple[bool, list[tuple[str, str, str]]]:
    items: list[tuple[str, str, str]] = []
    ok = True

    py_ver = ".".join(map(str, sys.version_info[:3]))
    items.append(("ok", "Python", f"{py_ver} @ {sys.executable}"))
    if sys.version_info < (3, 10):
        ok = False
        items.append(("error", "Python 版本", "需要 Python 3.10+（推荐 3.13）"))

    items.append(("ok", "平台", f"{platform.system()} {platform.machine()} ({sys.platform})"))
    if vendor_compatible():
        items.append(("ok", "随包 vendor", "匹配 Windows x64 / Python 3.13"))
    else:
        items.append(("warn", "随包 vendor", "与当前 Python 不匹配，将使用系统依赖（这是安全策略，不是错误）"))

    deps_ready, problems, used_vendor = ensure_dependencies(allow_pip=allow_pip)
    if deps_ready:
        mode = "vendor 补齐" if used_vendor else "系统依赖"
        items.append(("ok", "依赖", f"全部就绪（{mode}）"))
    else:
        ok = False
        items.append(("error", "依赖", "；".join(problems)[:600]))

    dir_errors = ensure_dirs()
    if dir_errors:
        ok = False
        items.append(("error", "目录", "；".join(dir_errors)))
    else:
        items.append(("ok", "目录", f"data / work / logs 可创建 ({ROOT})"))

    for label, env_name, default in (
        ("主业务库", "DB_PATH", ROOT / "data" / "wumi.db"),
        ("状态库", "WUMI_STATE_DB", ROOT / "data" / "wumi_state.db"),
        ("流量库", "WUMI_TRAFFIC_DB", ROOT / "data" / "wumi_traffic.db"),
    ):
        p = Path(os.environ.get(env_name, str(default)))
        parent_ok = True
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            test = p.parent / ".wumi_write_test"
            test.write_text("ok", encoding="utf-8")
            test.unlink(missing_ok=True)
        except Exception as exc:  # noqa: BLE001
            parent_ok = False
            ok = False
            items.append(("error", label, f"不可写: {p} ({exc})"))
        if parent_ok:
            items.append(("ok", label, str(p)))

    proxy = os.environ.get("WUMI_ACTIVE_PROXY", "").strip()
    if proxy:
        items.append(("ok", "主动流量代理", proxy))
    else:
        items.append(("warn", "主动流量代理", "未设置 WUMI_ACTIVE_PROXY（需要反溯源出口时请配置 socks5/http 代理）"))

    skills_dir = ROOT / "skills"
    skill_count = len([d for d in skills_dir.iterdir() if d.is_dir() and not d.name.startswith("_")]) if skills_dir.is_dir() else 0
    if skill_count:
        items.append(("ok", "技能库", f"{skill_count} 个技能目录"))
    else:
        ok = False
        items.append(("error", "技能库", f"未找到技能目录: {skills_dir}"))

    web_index = ROOT / "web" / "dist" / "index.html"
    items.append(("ok" if web_index.is_file() else "warn", "前端产物",
                  str(web_index) if web_index.is_file() else "web/dist/index.html 缺失，请构建前端或使用已打包版本"))

    return ok, items


def _tee_reader(proc: subprocess.Popen[str], log_handle: Any) -> None:
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            try:
                sys.stdout.write(line)
                sys.stdout.flush()
            except Exception:
                pass
            try:
                log_handle.write(line)
                log_handle.flush()
            except Exception:
                pass
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="WUMI 5.2 特别版 启动器")
    parser.add_argument("--host", default=os.environ.get("AUTOHUNTER_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("AUTOHUNTER_PORT", "18800")))
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    parser.add_argument("--check", action="store_true", help="只做环境体检后退出")
    parser.add_argument("--no-pip", action="store_true", help="缺少依赖时不自动 pip install")
    args = parser.parse_args(argv)

    ensure_dirs()

    if args.check:
        ok, items = build_diagnostics(allow_pip=False)
        _print_report("WUMI 环境体检", items)
        print("\n结果：" + ("通过（可以启动）" if ok else "存在阻断项，请先处理上面 [ERR] 项"))
        return 0 if ok else 1

    deps_ready, problems, used_vendor = ensure_dependencies(allow_pip=not args.no_pip)
    if not deps_ready:
        print("[WUMI] 依赖未就绪，无法启动：")
        for p in problems:
            print(f"  - {p}")
        print(f'\n请执行："{sys.executable}" -m pip install -r "{ROOT / "requirements.txt"}"')
        print("或安装 Python 3.13 后使用随包 vendor（Windows x64）。")
        return 1

    local_host = _local_host(args.host)
    url = f"http://{local_host}:{args.port}/"
    if health_ok(args.host, args.port):
        print(f"[WUMI] 检测到服务已在运行：{url}")
        if _should_open_browser(args.no_browser):
            try:
                webbrowser.open(url)
            except Exception:
                pass
        return 0
    if port_in_use(args.host, args.port):
        print(f"[WUMI] 端口 {args.port} 已被其他程序占用，请关闭占用程序或换端口：")
        print(f'       "{sys.executable}" "{Path(__file__).resolve()}" --port 18801')
        return 1

    env = build_env(args.host, args.port, use_vendor=used_vendor)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable, "-m", "uvicorn", "app.main:app",
        "--host", args.host, "--port", str(args.port),
    ]
    print("=" * 58)
    print(" WUMI 5.2 特别版 · 全自动 AI 漏洞挖掘平台")
    print(f" 地址：{url}")
    print(f" 日志：{LOG_FILE}")
    print(f" Python：{sys.executable} ({'.'.join(map(str, sys.version_info[:3]))})")
    print(f" 依赖：{'vendor 补齐' if used_vendor else '系统依赖'}")
    print(" 按 Ctrl+C 停止服务")
    print("=" * 58)

    with LOG_FILE.open("a", encoding="utf-8", errors="replace") as log_handle:
        log_handle.write(
            f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] starting uvicorn on {args.host}:{args.port} "
            f"python={sys.version.split()[0]} vendor={used_vendor}\n"
        )
        log_handle.flush()
        try:
            proc = subprocess.Popen(
                cmd, cwd=str(ROOT), env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[WUMI] 启动 uvicorn 失败: {exc}")
            return 1

        reader = threading.Thread(target=_tee_reader, args=(proc, log_handle), daemon=True)
        reader.start()

        if _should_open_browser(args.no_browser):
            threading.Thread(target=_browser_worker, args=(url, args.host, args.port), daemon=True).start()

        try:
            rc = proc.wait()
        except KeyboardInterrupt:
            print("\n[WUMI] 正在停止服务 ...")
            try:
                proc.terminate()
                proc.wait(timeout=8)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            rc = 0
        finally:
            reader.join(timeout=2)

    if rc not in (0, None):
        print(f"[WUMI] 服务退出，退出码 {rc}。请查看日志：{LOG_FILE}")
    return int(rc or 0)


if __name__ == "__main__":
    raise SystemExit(main())
