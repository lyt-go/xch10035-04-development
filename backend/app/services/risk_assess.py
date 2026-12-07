"""风险评估领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class RiskAssessService(BaseModuleService):
    MODULE = "risk_assess"
    ENTITY = "评估记录"
    OPERATION_TERM = "确认可控"
    ACTION_HOLD = None
    LIST_FIELDS = ["评估编号", "古树编号", "倒伏风险", "折枝风险", "雷击风险", "风灾风险", "评估人", "评估日期"]
    REQUIRED_FIELDS = ["评估编号", "古树编号", "倒伏风险"]
    STATUS_ORDER = ["已评估", "风险可控", "风险较高", "已处置"]
    ACTION_RULES = {"确认可控": "风险可控", "标记风险": "风险较高", "处置完成": "已处置"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict | None, str]:
        # 地面警戒回报核销前置校验：救护邀约已发、救护班尚未出发时，
        # 仍悬在路口的断枝不能被算作已处理。
        if action == "处置完成":
            from app.services.rescue_dispatch import dispatch_service
            blocked = dispatch_service.block_ground_completion(entry_id)
            if blocked:
                return None, blocked

        result = super().run_action(entry_id, action)

        # 处置完成联动：资格单按处置对象保留并追加闭环记录，不删除在途出勤。
        if result[0] is not None and action == "处置完成":
            from app.services.rescue_dispatch import dispatch_service
            dispatch_service.on_risk_completed(entry_id)
        return result
