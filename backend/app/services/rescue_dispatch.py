"""救护资格单（出勤派工）领域服务。

承载风险救护候办的核心规则：

1. 一个风险点在同一时刻只能存在一项有效出勤安排（待应答/已出车/已抵达），
   重复发出邀约时返回原资格单，使值班员重开候办页能继续同一次办理，
   已经出发的救护班不会被再派一遍。
2. 资格单先于应急救护记录生成；应急救护必须等资格单出车（救护班可签收）后
   才能开始救护。
3. 救护车已出发但未抵达时，调度员只能在事先授权的同一巡护范围内把同一救护班
   接续改派到新的风险点，车辆实际负责的现场随回报回传，出勤责任全程可查。
4. 资格单按处置对象（风险单）保留，风险处置完成只追加闭环记录，不删除资格单。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.store import store

# 仍占用出勤力量、构成“有效出勤安排”的状态。
ACTIVE_STATUSES = ("待应答", "已出车", "已抵达")
DISPATCH_STATUSES = ("待应答", "已出车", "已抵达", "已收班")
MODULE = "rescue_dispatch"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class RescueDispatchService:
    """救护资格单的查询、邀约、出车、改派与闭环。"""

    MODULE = MODULE

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------
    def active_dispatch_for_risk(self, risk_id: int) -> dict[str, Any] | None:
        """返回某风险点当前有效的出勤安排；无有效安排时返回 None。"""
        return next(
            (
                row
                for row in store.rows(MODULE)
                if row.get("风险评估ID") == risk_id and row.get("状态") in ACTIVE_STATUSES
            ),
            None,
        )

    def get_dispatch(self, dispatch_id: int) -> dict[str, Any] | None:
        return store.find(MODULE, dispatch_id)

    def pending_worklist(self) -> list[dict[str, Any]]:
        """风险救护候办：按紧急度排序的高风险单，并带上各自的出勤办理状态。

        候办视图按处置对象保留风险单——即使风险单已处置，只要还有未收班的
        资格单挂在它上面，仍然列出，避免地面回报把未完成的出勤悄悄核销。
        """
        risks = store.rows("risk_assess")
        dispatches = store.rows(MODULE)
        items: list[dict[str, Any]] = []
        for risk in risks:
            # 关联资格单含当前处置对象，也含经接续改派离开、但改派记录仍指向本风险单的资格单，
            # 使资格单按处置对象全程可追溯。
            related = [
                d for d in dispatches
                if d.get("风险评估ID") == risk["id"]
                or any(h.get("风险评估ID") == risk["id"] for h in d.get("改派记录", []))
            ]
            active = next(
                (
                    d for d in related
                    if d.get("状态") in ACTIVE_STATUSES and d.get("风险评估ID") == risk["id"]
                ),
                None,
            )
            # 候办按处置对象保留风险单：高风险待办、在途出勤、或曾进入救护办理
            # （含已处置后被接续改派走的风险单，如 R8）都继续列出，可追溯。
            if risk.get("status") != "风险较高" and active is None and not related:
                continue
            items.append({
                "risk": risk,
                "dispatch": active,
                "dispatch_history": related,
                "in_progress": active is not None,
            })
        # 紧急度高、仍待办理（无有效出勤）的风险单排在最前。
        urgency_rank = {"高": 0, "中": 1, "低": 2}
        items.sort(
            key=lambda item: (
                item["in_progress"],
                urgency_rank.get(str(item["risk"].get("紧急度", "中")), 1),
                item["risk"]["id"],
            )
        )
        return items

    def handover_report(self) -> list[dict[str, Any]]:
        """风险评估交班记录：仍需派人的报案（高风险且没有有效出勤安排）。"""
        result = []
        for item in self.pending_worklist():
            risk = item["risk"]
            if risk.get("status") == "风险较高" and item["dispatch"] is None:
                result.append({
                    "风险评估ID": risk["id"],
                    "评估编号": risk.get("评估编号"),
                    "古树编号": risk.get("古树编号"),
                    "巡护范围": risk.get("巡护范围"),
                    "风险位置": risk.get("风险位置"),
                    "紧急度": risk.get("紧急度"),
                    "倒伏风险": risk.get("倒伏风险"),
                    "折枝风险": risk.get("折枝风险"),
                    "状态": risk.get("status"),
                    "原因": "风险较高且无有效出勤安排，仍需派人",
                })
        return result

    # ------------------------------------------------------------------
    # 办理动作
    # ------------------------------------------------------------------
    def issue_invitation(
        self, risk_id: int, operator: str = "救护值班员"
    ) -> tuple[dict[str, Any] | None, str]:
        """对风险单发出救护邀约，生成救护资格单并登记应急救护报案。

        幂等：同一风险点已存在有效出勤安排时直接返回原资格单，
        邀请回应中断后重开候办页仍能继续同一次办理。
        """
        risk = store.find("risk_assess", risk_id)
        if risk is None:
            return None, f"风险评估单 {risk_id} 不存在，无法发出救护邀约"
        if risk.get("status") != "风险较高":
            return None, f"风险单 {risk.get('评估编号')} 当前状态为{risk.get('status')}，不在救护候办范围"

        with store.edit(MODULE):
            existing = self.active_dispatch_for_risk(risk_id)
            if existing is not None:
                return existing, (
                    f"风险单 {risk.get('评估编号')} 已存在有效出勤安排"
                    f"（资格单 {existing['救护资格单编号']}，状态：{existing['状态']}），继续原办理"
                )
            rows = store.rows(MODULE)
            new_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            dispatch = {
                "id": new_id,
                "救护资格单编号": f"DSP-{new_id:04d}",
                "风险评估ID": risk["id"],
                "评估编号": risk.get("评估编号"),
                "古树编号": risk.get("古树编号"),
                "巡护范围": risk.get("巡护范围", ""),
                "授权范围": risk.get("巡护范围", ""),
                "风险位置": risk.get("风险位置", ""),
                "实际现场": "",
                "状态": "待应答",
                "pending": True,
                "abnormal": False,
                "司机": "",
                "车辆": "",
                "值班员": operator,
                "救护记录ID": None,
                "邀约时间": _now(),
                "出车时间": "",
                "抵达时间": "",
                "收班时间": "",
                "改派记录": [],
                "闭环记录": [],
                "来源回报": risk.get("回报来源", ""),
            }
            rows.append(dispatch)

        # 资格单进入应急救护：登记一条待签收的救护报案（独立事务，避免嵌套写锁）。
        with store.edit("emergency_rescue"):
            rescue_rows = store.rows("emergency_rescue")
            rescue_id = max((int(r.get("id", 0)) for r in rescue_rows), default=0) + 1
            rescue_entry = {
                "id": rescue_id,
                "status": "已发现",
                "pending": True,
                "abnormal": False,
                "救护编号": f"EMER-DSP-{dispatch['救护资格单编号']}",
                "古树编号": risk.get("古树编号"),
                "受灾类型": f"风险单{risk.get('评估编号')}救护邀约",
                "受损程度": risk.get("折枝风险") or risk.get("倒伏风险") or "待现场核验",
                "救护措施": "待救护班签收后开展",
                "救护效果": "",
                "救护人": "",
                "救护日期": _now(),
                "资格单编号": dispatch["救护资格单编号"],
                "巡护范围": risk.get("巡护范围", ""),
                "风险位置": risk.get("风险位置", ""),
            }
            rescue_rows.append(rescue_entry)

        with store.edit(MODULE):
            stored = store.find(MODULE, dispatch["id"])
            if stored is not None:
                stored["救护记录ID"] = rescue_id

        return store.find(MODULE, dispatch["id"]), (
            f"已向救护班发出救护邀约，资格单 {dispatch['救护资格单编号']} 进入应急救护待签收"
        )

    def depart(
        self, dispatch_id: int, driver: str = "", vehicle: str = ""
    ) -> tuple[dict[str, Any] | None, str]:
        """救护班应答邀约并出车；已出车的资格单不能重复派车。"""
        with store.edit(MODULE):
            dispatch = store.find(MODULE, dispatch_id)
            if dispatch is None:
                return None, f"救护资格单 {dispatch_id} 不存在"
            if dispatch["状态"] != "待应答":
                return None, (
                    f"资格单 {dispatch['救护资格单编号']} 状态为{dispatch['状态']}，"
                    "救护班已经出发，不能重复派车"
                )
            dispatch["状态"] = "已出车"
            dispatch["司机"] = driver or dispatch.get("司机") or "路救驾"
            dispatch["车辆"] = vehicle or dispatch.get("车辆") or "救护-甲01"
            dispatch["出车时间"] = _now()
            dispatch["实际现场"] = dispatch.get("风险位置", "")
        return self.get_dispatch(dispatch_id), (
            f"救护班已出车（司机：{self.get_dispatch(dispatch_id)['司机']}）"
        )

    def report_arrival(self, dispatch_id: int) -> tuple[dict[str, Any] | None, str]:
        """车辆抵达现场。"""
        with store.edit(MODULE):
            dispatch = store.find(MODULE, dispatch_id)
            if dispatch is None:
                return None, f"救护资格单 {dispatch_id} 不存在"
            if dispatch["状态"] != "已出车":
                return None, f"资格单状态为{dispatch['状态']}，不能登记抵达"
            dispatch["状态"] = "已抵达"
            dispatch["抵达时间"] = _now()
        return self.get_dispatch(dispatch_id), "车辆已抵达现场"

    def reassign(
        self, dispatch_id: int, new_risk_id: int, reason: str = ""
    ) -> tuple[dict[str, Any] | None, str]:
        """出车途中接续改派：仅允许在事先授权的同一巡护范围内办理。

        原风险点的处置对象保留在改派记录里，同一风险点始终只有一项有效出勤安排。
        """
        with store.edit(MODULE):
            dispatch = store.find(MODULE, dispatch_id)
            if dispatch is None:
                return None, f"救护资格单 {dispatch_id} 不存在"
            if dispatch["状态"] != "已出车":
                return None, (
                    f"资格单状态为{dispatch['状态']}：只有已出车、未抵达的救护班才能接续改派"
                )
            new_risk = store.find("risk_assess", new_risk_id)
            if new_risk is None:
                return None, f"风险评估单 {new_risk_id} 不存在"
            if new_risk.get("status") != "风险较高":
                return None, f"风险单 {new_risk.get('评估编号')} 状态为{new_risk.get('status')}，无需接续出勤"
            if new_risk_id == dispatch["风险评估ID"]:
                return dispatch, "新风险点与当前处置对象相同，无需改派"
            if new_risk.get("巡护范围") != dispatch.get("授权范围"):
                return None, (
                    f"风险单 {new_risk.get('评估编号')} 位于{new_risk.get('巡护范围')}，"
                    f"超出本救护班事先授权的巡护范围{dispatch.get('授权范围')}，不得接续改派"
                )
            occupied = self.active_dispatch_for_risk(new_risk_id)
            if occupied is not None and occupied["id"] != dispatch_id:
                return None, (
                    f"风险单 {new_risk.get('评估编号')} 已有有效出勤安排"
                    f"（资格单 {occupied['救护资格单编号']}），同一风险点不能重复派车"
                )
            previous = {
                "风险评估ID": dispatch["风险评估ID"],
                "评估编号": dispatch["评估编号"],
                "风险位置": dispatch["风险位置"],
                "改派时间": _now(),
                "原因": reason or "出车途中原风险处置完成，巡护范围内新风险升高",
            }
            dispatch.setdefault("改派记录", []).append(previous)
            dispatch["风险评估ID"] = new_risk["id"]
            dispatch["评估编号"] = new_risk.get("评估编号")
            dispatch["古树编号"] = new_risk.get("古树编号")
            dispatch["巡护范围"] = new_risk.get("巡护范围", "")
            dispatch["风险位置"] = new_risk.get("风险位置", "")
            dispatch["实际现场"] = new_risk.get("风险位置", "")
        return self.get_dispatch(dispatch_id), (
            f"救护班已在授权巡护范围内接续改派至风险单"
            f" {self.get_dispatch(dispatch_id)['评估编号']}，实际现场已回传"
        )

    def report_site(self, dispatch_id: int, site: str) -> tuple[dict[str, Any] | None, str]:
        """回传车辆实际负责的现场。"""
        with store.edit(MODULE):
            dispatch = store.find(MODULE, dispatch_id)
            if dispatch is None:
                return None, f"救护资格单 {dispatch_id} 不存在"
            if dispatch["状态"] not in ACTIVE_STATUSES:
                return None, "资格单已收班，不能再回传现场"
            dispatch["实际现场"] = site
        return self.get_dispatch(dispatch_id), f"已回传车辆实际负责现场：{site}"

    def close_dispatch(self, dispatch_id: int) -> tuple[dict[str, Any] | None, str]:
        """收班：终结有效出勤安排。"""
        with store.edit(MODULE):
            dispatch = store.find(MODULE, dispatch_id)
            if dispatch is None:
                return None, f"救护资格单 {dispatch_id} 不存在"
            if dispatch["状态"] == "已收班":
                return dispatch, "资格单已收班"
            dispatch["状态"] = "已收班"
            dispatch["pending"] = False
            dispatch["收班时间"] = _now()
        return self.get_dispatch(dispatch_id), "救护班已收班，出勤安排终结"

    def on_risk_completed(self, risk_id: int) -> None:
        """风险单处置完成后的联动：在资格单上追加闭环记录，不删除、不顶替资格单。"""
        with store.edit(MODULE):
            for dispatch in store.rows(MODULE):
                if dispatch.get("风险评估ID") != risk_id:
                    continue
                dispatch.setdefault("闭环记录", []).append({
                    "时间": _now(),
                    "结果": "风险单处置完成",
                    "资格单状态": dispatch.get("状态"),
                })

    def block_ground_completion(self, risk_id: int) -> str | None:
        """地面警戒回报核销校验。

        仍有「待应答」资格单（救护班尚未出发、断枝仍悬在路口）时，
        不允许把风险单算作已处理；已出车的在途出勤同样保留在候办中可查。
        """
        active = self.active_dispatch_for_risk(risk_id)
        if active is not None and active["状态"] == "待应答":
            return (
                f"风险单已发出救护邀约（资格单 {active['救护资格单编号']}），"
                "救护班尚未出发，地面警戒回报不能将仍悬在现场的隐患算作已处理"
            )
        return None


dispatch_service = RescueDispatchService()
