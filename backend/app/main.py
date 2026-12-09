"""
纹深控制面：只回 title/summary/lines/table/tables/report，禁止把原始结构包甩给页面。
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from harness import suite

app = FastAPI(title="纹深", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def ui_only(payload: dict) -> dict:
    """Strip anything the page must not render as a raw dump."""
    out: dict[str, Any] = {
        "title": payload.get("title") or "",
        "summary": payload.get("summary") or "",
        "lines": list(payload.get("lines") or []),
    }
    if payload.get("table") is not None:
        out["table"] = payload["table"]
    if payload.get("tables"):
        out["tables"] = payload["tables"]
    if payload.get("report"):
        out["report"] = payload["report"]
    if "ok" in payload:
        out["ok"] = bool(payload["ok"])
    if payload.get("active_policy"):
        out["active_policy"] = payload["active_policy"]
    if "swap_ok" in payload:
        out["swap_ok"] = bool(payload["swap_ok"])
    # Never forward keys like log / raw / dump / payload / json / checks / errors
    return out


@app.get("/api/health")
def health():
    return ui_only(
        {
            "title": "健康",
            "summary": "纹深控制面可用",
            "lines": ["同步队列器件观测就绪"],
            "ok": True,
        }
    )


@app.get("/api/catalog")
def api_catalog():
    return ui_only(suite.catalog_view())


@app.post("/api/wave")
def api_wave():
    return ui_only(suite.run_simulation())


@app.get("/api/scoreboard")
def api_scoreboard():
    return ui_only(suite.scoreboard_view())


@app.get("/api/flags")
def api_flags():
    return ui_only(suite.flags_view())


@app.get("/api/levels")
def api_levels():
    return ui_only(suite.level_view())


@app.get("/api/gap")
def api_gap():
    """间隙写入水位权威：两档逐拍对照、中途弹出、乙隔离、拉长间隙核对视图。"""
    return ui_only(suite.gap_view())


@app.get("/api/policy")
def api_policy_get():
    """当前间隙水位权威与两档对照（读已有 gap 日志，不重跑仿真）。"""
    return ui_only(suite.gap_policy_view())


@app.post("/api/policy")
async def api_policy_set(request: Request):
    """翻面间隙水位权威：写 harness/policies/active 标记，随后可重跑 run_gap active。"""
    try:
        body = await request.json()
    except Exception:
        body = {}
    name = (body or {}).get("policy") if isinstance(body, dict) else None
    if not name:
        from harness import policy as policy_mod
        name = policy_mod.active_policy()
    try:
        suite.set_active_policy(str(name))
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"detail": str(exc)})
    return ui_only(suite.gap_policy_view())


@app.post("/api/synth")
def api_synth():
    return ui_only(suite.run_synth())


@app.post("/api/suite")
def api_suite():
    return ui_only(suite.run_suite())


@app.get("/api/contrast")
def api_contrast():
    return ui_only(suite.contrast_view())
