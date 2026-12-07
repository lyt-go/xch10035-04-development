"""应急救护领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.store import store


class EmergencyRescueService(BaseModuleService):
    MODULE = "emergency_rescue"
    ENTITY = "救护记录"
    OPERATION_TERM = "开始救护"
    ACTION_HOLD = None
    LIST_FIELDS = ["救护编号", "古树编号", "受灾类型", "受损程度", "救护措施", "救护效果", "救护人", "救护日期"]
    REQUIRED_FIELDS = ["救护编号", "古树编号", "受灾类型"]
    STATUS_ORDER = ["已发现", "救护中", "已救护", "持续观察"]
    ACTION_RULES = {"开始救护": "救护中", "救护完成": "已救护", "持续观察": "持续观察"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict | None, str]:
        # 由救护资格单进入应急救护的报案，必须等救护班出车（资格单可签收）后才能开始救护。
        if action == "开始救护":
            entry = self.get_entry(entry_id)
            ticket_no = entry.get("资格单编号") if entry else None
            if ticket_no:
                ticket = next(
                    (
                        row
                        for row in store.rows("rescue_dispatch")
                        if row.get("救护资格单编号") == ticket_no
                    ),
                    None,
                )
                if ticket is None:
                    return None, f"救护记录关联的资格单 {ticket_no} 不存在，不能开始救护"
                if ticket["状态"] == "待应答":
                    return None, (
                        f"救护资格单 {ticket_no} 尚待救护班应答出车，"
                        "资格单进入应急救护并出车后才能开始救护"
                    )
        return super().run_action(entry_id, action)
