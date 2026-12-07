"""风险救护候办与救护资格单接口。

固定路径 /api/rescue-dispatch/* 必须先于通用 /api/{module} 资源路由注册，
否则会被动态路径抢先匹配。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.schemas import ActionResult
from app.services.rescue_dispatch import dispatch_service

router = APIRouter(prefix="/api/rescue-dispatch", tags=["风险救护候办"])


class InvitePayload(BaseModel):
    risk_id: int
    operator: str | None = None


class ReassignPayload(BaseModel):
    risk_id: int
    reason: str | None = None


class SitePayload(BaseModel):
    site: str


class DepartPayload(BaseModel):
    driver: str | None = None
    vehicle: str | None = None


def _as_result(result: tuple[dict[str, Any] | None, str]) -> ActionResult:
    entry, message = result
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.get("/worklist")
def worklist() -> dict[str, Any]:
    """救护值班员的风险救护候办视图：按紧急度排列的风险单及出勤办理状态。"""
    items = dispatch_service.pending_worklist()
    return {
        "items": items,
        "total": len(items),
        "waiting": sum(1 for item in items if not item["in_progress"]),
        "in_progress": sum(1 for item in items if item["in_progress"]),
    }


@router.get("/handover")
def handover() -> dict[str, Any]:
    """风险评估交班记录：哪些报案仍需派人。"""
    items = dispatch_service.handover_report()
    return {"items": items, "total": len(items)}


@router.post("/invite", response_model=ActionResult)
def invite(payload: InvitePayload) -> ActionResult:
    """值班员对选中的风险单发出救护邀约（幂等，重复邀约继续同一次办理）。"""
    return _as_result(
        dispatch_service.issue_invitation(payload.risk_id, payload.operator or "救护值班员")
    )


@router.get("/{dispatch_id}", response_model=dict)
def detail(dispatch_id: int) -> dict[str, Any]:
    """派工详情：供应急救护刷新核对司机、车辆与实际现场。"""
    dispatch = dispatch_service.get_dispatch(dispatch_id)
    if dispatch is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail=f"救护资格单 {dispatch_id} 不存在")
    return dispatch


@router.post("/{dispatch_id}/depart", response_model=ActionResult)
def depart(dispatch_id: int, payload: DepartPayload | None = None) -> ActionResult:
    payload = payload or DepartPayload()
    return _as_result(dispatch_service.depart(dispatch_id, payload.driver or "", payload.vehicle or ""))


@router.post("/{dispatch_id}/arrive", response_model=ActionResult)
def arrive(dispatch_id: int) -> ActionResult:
    return _as_result(dispatch_service.report_arrival(dispatch_id))


@router.post("/{dispatch_id}/reassign", response_model=ActionResult)
def reassign(dispatch_id: int, payload: ReassignPayload) -> ActionResult:
    """出车途中在事先授权的巡护范围内接续安排到新的风险点。"""
    return _as_result(
        dispatch_service.reassign(dispatch_id, payload.risk_id, payload.reason or "")
    )


@router.post("/{dispatch_id}/site", response_model=ActionResult)
def report_site(dispatch_id: int, payload: SitePayload) -> ActionResult:
    """回传车辆实际负责的现场。"""
    return _as_result(dispatch_service.report_site(dispatch_id, payload.site))


@router.post("/{dispatch_id}/close", response_model=ActionResult)
def close(dispatch_id: int) -> ActionResult:
    return _as_result(dispatch_service.close_dispatch(dispatch_id))
