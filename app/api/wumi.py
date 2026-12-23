"""WUMI 融合能力 API：技能库、流量录制、事实、轨迹、续跑、规矩、体检、验收器。"""
from __future__ import annotations

import importlib
import importlib.metadata
import os
import platform
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Body

from app.wumi import VERSION, EDITION, doctrine, opsec, traits
from app.wumi import traffic as wumi_traffic
from app.wumi import state as wumi_state
from app.wumi import skills as wumi_skills

router = APIRouter(prefix="/api/wumi", tags=["wumi"])

_ROOT = Path(__file__).resolve().parents[2]


@router.get("/about")
async def about():
    return {
        "name": "WUMI",
        "version": VERSION,
        "edition": EDITION,
        "fusion": ["WUMI 5.2 特别版"],
        "skills": len(wumi_skills.list_skills()),
        "doctrine_version": doctrine.DOCTRINE_VERSION,
        "capabilities": traits.CAPABILITIES,
    }


@router.get("/stats")
async def stats():
    st = wumi_state.counts()
    tr = wumi_traffic.stats()
    doc_sections = doctrine.get_doctrine()["sections"]
    doctrine_counts = {
        key: {"sections": len(secs), "items": sum(len(sec.get("items") or []) for sec in secs)}
        for key, secs in doc_sections.items()
    }
    return {
        "ok": True,
        "skills": len(wumi_skills.list_skills()),
        "skill_domains": wumi_skills.skill_domains(),
        "traffic": tr,
        "facts": st["facts"],
        "traces": st["steps"],
        "resume": st["turns"],
        "frontier": st["frontier"],
        "doctrine": doctrine_counts,
        "doctrine_version": doctrine.DOCTRINE_VERSION,
    }


@router.get("/timeline")
async def timeline(days: int = 14):
    """近 N 日活动时序（流量 / 事实 / 轨迹），供中枢可视化。"""
    days = max(7, min(int(days or 14), 90))
    today = datetime.now().date()
    dates = [(today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
    start_day = today - timedelta(days=days - 1)
    start_ts = time.mktime(start_day.timetuple())
    tr = wumi_traffic.timeline(start_ts)
    st = wumi_state.timeline(start_ts)
    items = []
    totals = {"traffic": 0, "facts": 0, "traces": 0, "total": 0}
    for d in dates:
        traffic_n = int(tr.get(d, 0))
        facts_n = int((st.get("facts") or {}).get(d, 0))
        traces_n = int((st.get("traces") or {}).get(d, 0))
        total_n = traffic_n + facts_n + traces_n
        totals["traffic"] += traffic_n
        totals["facts"] += facts_n
        totals["traces"] += traces_n
        totals["total"] += total_n
        items.append({
            "date": d, "label": d[5:], "traffic": traffic_n, "facts": facts_n,
            "traces": traces_n, "total": total_n,
        })
    return {"ok": True, "days": days, "items": items, "totals": totals}


@router.get("/doctrine")
async def get_doctrine():
    data = doctrine.get_doctrine()
    data["ok"] = True
    return data


@router.get("/doctor")
async def doctor():
    checks: list[dict[str, str]] = []

    def add(name: str, status: str, detail: str) -> None:
        checks.append({"name": name, "status": status, "detail": detail})

    # Python / 平台
    py_ok = sys.version_info >= (3, 10)
    add("Python", "ok" if py_ok else "error",
        f"{sys.version.split()[0]} @ {sys.executable}")
    add("运行平台", "ok", platform.platform())

    # 核心依赖版本
    dep_versions: dict[str, str] = {}
    dep_ok = True
    for module_name, pkg_name in (
        ("fastapi", "fastapi"), ("uvicorn", "uvicorn"), ("httpx", "httpx"),
        ("pydantic", "pydantic"), ("sqlalchemy", "sqlalchemy"), ("aiosqlite", "aiosqlite"),
        ("openai", "openai"), ("greenlet", "greenlet"), ("websockets", "websockets"),
        ("python_multipart", "python-multipart"),
    ):
        try:
            importlib.import_module(module_name)
            try:
                ver = importlib.metadata.version(pkg_name)
            except Exception:
                ver = "已加载"
            dep_versions[module_name] = ver
        except Exception as exc:  # noqa: BLE001
            if module_name == "python_multipart":
                try:
                    importlib.import_module("multipart")
                    dep_versions["multipart"] = "已加载"
                    continue
                except Exception:
                    pass
            dep_ok = False
            dep_versions[module_name] = f"缺失({type(exc).__name__})"
    add("运行依赖", "ok" if dep_ok else "error",
        " / ".join(f"{k}={v}" for k, v in dep_versions.items()))

    # 数据路径可写性
    paths = {
        "root": str(_ROOT),
        "data_dir": str(_ROOT / "data"),
        "main_db": os.environ.get("DB_PATH", str(_ROOT / "data" / "wumi.db")),
        "state_db": str(wumi_state.DB_PATH),
        "traffic_db": str(wumi_traffic._TRAFFIC_DB),
        "work_dir": os.environ.get("WORKER_WORK_ROOT", str(_ROOT / "work")),
        "log_file": str(_ROOT / "logs" / "wumi.log"),
    }
    for label, p_str in (
        ("主业务库", paths["main_db"]),
        ("WUMI 状态库", paths["state_db"]),
        ("流量库", paths["traffic_db"]),
    ):
        try:
            parent = Path(p_str).resolve().parent
            parent.mkdir(parents=True, exist_ok=True)
            probe = parent / ".wumi_doctor_write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            add(label, "ok", f"{p_str}（目录可写）")
        except Exception as exc:  # noqa: BLE001
            add(label, "error", f"{p_str} 不可写: {exc}")

    # 状态库读数（顺带验证 SQLite 可访问）
    try:
        counts = wumi_state.counts()
        tr = wumi_traffic.stats()
        add("状态库", "ok",
            f"facts={counts['facts']} / traces={counts['steps']} / resume={counts['turns']} / frontier={counts['frontier']}")
        add("观测库", "ok", f"样本 {tr.get('total', 0)} · 主机 {tr.get('hosts', 0)}")
    except Exception as exc:  # noqa: BLE001
        add("WUMI 数据库", "error", f"读取失败: {exc}")

    # 技能 / 前端
    skill_count = len(wumi_skills.list_skills())
    add("能力资产", "ok" if skill_count >= 48 else "warn",
        f"{skill_count} 项专项能力 · 含通用规范" if skill_count else "能力目录为空")
    index_file = _ROOT / "web" / "dist" / "index.html"
    add("前端资源", "ok" if index_file.is_file() else "warn",
        "界面资源已就绪" if index_file.is_file() else "界面资源待构建")

    # LLM / FOFA 配置（只报是否已配置，绝不返回密钥）
    llm_info: dict = {"configured": False, "base_url": "", "model": ""}
    fofa_info: dict = {"configured": False, "base_url": ""}
    try:
        from app.settings_service import effective_settings
        eff = effective_settings()
        llm = eff.get("llm", {}) or {}
        llm_key_set = bool(str(llm.get("api_key") or "").strip())
        llm_info = {
            "configured": llm_key_set,
            "base_url": llm.get("base_url", ""),
            "model": llm.get("model", ""),
        }
        add("模型通道", "ok" if llm_key_set else "warn",
            f"已接入 · {llm_info['base_url']} / {llm_info['model']}" if llm_key_set
            else "待接入 · 前往系统配置填写 API 密钥后，即可解锁完整任务编排与自动化验证")
        fofa = eff.get("fofa", {}) or {}
        fofa_key_set = bool(str(fofa.get("key") or "").strip())
        fofa_info = {"configured": fofa_key_set, "base_url": fofa.get("base_url", "")}
        add("测绘通道", "ok" if fofa_key_set else "warn",
            f"已接入 · {fofa_info['base_url']}" if fofa_key_set
            else "可选接入 · 未接入时仍可使用手动清单与单站协作模式")
    except Exception as exc:  # noqa: BLE001
        add("配置读取", "warn", f"无法读取设置缓存: {exc}")

    # 主动流量代理 / 反溯源
    opsec_info = opsec.status()
    add("反溯源出口", "ok" if opsec_info.get("configured") else "warn",
        f"代理出口已启用 · {opsec_info.get('proxy')}" if opsec_info.get("configured")
        else "当前为直连出口 · 需要反溯源时配置 WUMI_ACTIVE_PROXY 即可切换为代理出口")

    # 随包 vendor 状态
    vendor_pyd = list((_ROOT / "vendor" / "greenlet").glob("_greenlet.cp313-win_amd64.pyd"))
    vendor_compat = sys.platform == "win32" and sys.version_info[:2] == (3, 13) and bool(vendor_pyd)
    add("随包 vendor", "ok" if (dep_ok or vendor_compat) else "warn",
        "当前 Python 与 vendor 匹配，可离线补齐依赖" if vendor_compat
        else "当前 Python 不使用 vendor（系统依赖运行；vendor 仅适配 Windows x64 / Python 3.13）")

    errors = sum(1 for c in checks if c["status"] == "error")
    warns = sum(1 for c in checks if c["status"] == "warn")
    return {
        "ok": errors == 0,
        "ready_to_run": errors == 0 and dep_ok and llm_info.get("configured", False),
        "errors": errors,
        "warnings": warns,
        "version": VERSION,
        "edition": EDITION,
        "doctrine_version": doctrine.DOCTRINE_VERSION,
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "platform": platform.platform(),
        "paths": paths,
        "skills": {"count": skill_count},
        "frontend_built": index_file.is_file(),
        "deps": {"ok": dep_ok, "versions": dep_versions},
        "vendor": {"compatible": vendor_compat, "exists": (_ROOT / "vendor").is_dir()},
        "llm": llm_info,
        "fofa": fofa_info,
        "proxy": opsec_info,
        "checks": checks,
    }


@router.post("/acceptance/check")
async def acceptance_check(payload: dict = Body(...)):
    """本地验收器：传入 Finding（可直接传 finding 字段，或 {finding, src_type}）。"""
    data = payload.get("finding") if isinstance(payload.get("finding"), dict) else payload
    src_type = payload.get("src_type") or payload.get("mode") or "edusrc"
    return doctrine.acceptance_check(data, src_type=src_type)


@router.get("/skills")
async def list_skills():
    return {"count": len(wumi_skills.list_skills()), "skills": wumi_skills.list_skills()}


@router.get("/skills/search")
async def search_skills(q: str = "", limit: int = 12):
    hits = wumi_skills.search_skills(q, limit=max(1, min(int(limit or 12), 60)))
    return {"ok": True, "count": len(hits), "query": q, "hits": hits}


@router.get("/skills/{name}")
async def get_skill(name: str):
    content = wumi_skills.load_skill(name)
    if not content:
        return {"ok": False, "error": f"技能不存在: {name}"}
    return {"ok": True, "name": name, "content": content}


@router.get("/traffic/search")
async def traffic_search(host: str = "", body_contains: str = "", method: str = "",
                         status: int | None = None, limit: int = 5, task_id: str = ""):
    if not host:
        return {"ok": False, "error": "host 必填"}
    rows = wumi_traffic.search(host=host, body_contains=body_contains, method=method,
                               status=status, limit=limit, task_id=task_id)
    return {"ok": True, "count": len(rows), "exchanges": rows}


@router.get("/traffic/recent")
async def traffic_recent(limit: int = 20, task_id: str = "", target_id: str = ""):
    rows = wumi_traffic.recent(limit=limit, task_id=task_id, target_id=target_id)
    return {"ok": True, "count": len(rows), "exchanges": rows}


@router.get("/traffic/{exchange_id}")
async def traffic_get(exchange_id: str):
    row = wumi_traffic.get(exchange_id)
    if not row:
        return {"ok": False, "error": "未找到该流量 id"}
    return {"ok": True, "exchange": row}


@router.get("/facts")
async def facts(task_id: str = "", target_id: str = "", query: str = "", limit: int = 40):
    rows = wumi_state.list_facts(task_id=task_id, target_id=target_id, query=query, limit=limit)
    return {"ok": True, "count": len(rows), "facts": rows}


@router.get("/traces")
async def traces(task_id: str = "", query: str = "", limit: int = 20):
    rows = wumi_state.search_steps(task_id=task_id, query=query, limit=limit)
    return {"ok": True, "count": len(rows), "traces": rows}


@router.get("/resume")
async def resume_list(limit: int = 50):
    rows = wumi_state.list_turns(limit=limit)
    return {"ok": True, "count": len(rows), "turns": rows}


@router.get("/resume/{key:path}")
async def resume_get(key: str):
    row = wumi_state.load_turn(key)
    if not row:
        return {"ok": False, "error": "未找到该续跑记录"}
    return {"ok": True, "key": key, "turn": row}


@router.delete("/resume/{key:path}")
async def resume_delete(key: str):
    wumi_state.clear_turn(key)
    return {"ok": True, "key": key, "deleted": True}


@router.get("/frontier")
async def frontier_list(limit: int = 100):
    rows = wumi_state.list_frontier(limit=limit)
    return {"ok": True, "count": len(rows), "frontiers": rows}
