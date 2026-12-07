"""风险救护候办与救护资格单（出勤派工）业务测试。

完整还原值班场景：
候办先发 R8 邀约 → 救护班出车 → 途中 R8 处置完成、同巡护范围 R9 升高
→ 调度员在授权范围内接续改派 R9、回传实际现场 → 交班记录核对仍需派人的报案。
并覆盖：同一风险点唯一有效出勤、邀约中断可继续、不重复派车、地面回报核销拦截。
"""
from __future__ import annotations

import os
import sys
import tempfile

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    fd, path = tempfile.mkstemp(suffix=".sqlite3")
    os.close(fd)
    old_db = os.environ.get("WORKBENCH_DB")
    os.environ["WORKBENCH_DB"] = path
    for mod in list(sys.modules):
        if mod.startswith("app"):
            del sys.modules[mod]

    from app.main import app
    yield TestClient(app)

    if old_db is not None:
        os.environ["WORKBENCH_DB"] = old_db
    else:
        os.environ.pop("WORKBENCH_DB", None)
    try:
        os.unlink(path)
    except OSError:
        pass


def _risk_id(client: TestClient, code: str) -> int:
    """从候办视图按评估编号取风险单 id。"""
    data = client.get("/api/rescue-dispatch/worklist").json()
    for item in data["items"]:
        if item["risk"]["评估编号"] == code:
            return int(item["risk"]["id"])
    raise AssertionError(f"候办中未找到风险单 {code}")


class TestRescueWorklist:
    def test_worklist_lists_high_risks_by_urgency(self, client):
        data = client.get("/api/rescue-dispatch/worklist").json()
        codes = [item["risk"]["评估编号"] for item in data["items"]]
        # R8、R9 同为高紧急度，按 id 升序，R8 在前。
        assert "R8" in codes and "R9" in codes
        assert codes.index("R8") < codes.index("R9")
        assert data["waiting"] >= 2
        # 初始无在途出勤。
        assert all(item["in_progress"] is False for item in data["items"])

    def test_handover_lists_unstaffed_risks(self, client):
        data = client.get("/api/rescue-dispatch/handover").json()
        codes = {item["评估编号"] for item in data["items"]}
        assert {"R8", "R9"} <= codes
        assert all(item["原因"] for item in data["items"])


class TestInvitationAndUniqueness:
    def test_invite_creates_ticket_and_rescue_report(self, client):
        r8 = _risk_id(client, "R8")
        resp = client.post("/api/rescue-dispatch/invite", json={"risk_id": r8})
        assert resp.status_code == 200
        result = resp.json()
        assert result["ok"] is True
        ticket = result["entry"]
        assert ticket["状态"] == "待应答"
        assert ticket["风险评估ID"] == r8
        assert ticket["授权范围"] == "云栖步道A段"

        # 资格单进入应急救护，生成待签收报案。
        from app.store import store
        linked = [
            r for r in store.rows("emergency_rescue")
            if r.get("资格单编号") == ticket["救护资格单编号"]
        ]
        assert len(linked) == 1
        assert linked[0]["status"] == "已发现"

    def test_duplicate_invite_keeps_same_ticket(self, client):
        r8 = _risk_id(client, "R8")
        first = client.post("/api/rescue-dispatch/invite", json={"risk_id": r8}).json()
        # 模拟邀请回应中断、值班员重开候办页再次发出邀约。
        second = client.post("/api/rescue-dispatch/invite", json={"risk_id": r8}).json()
        assert second["ok"] is True
        assert second["entry"]["id"] == first["entry"]["id"]
        assert "继续原办理" in second["message"]

        from app.store import store
        tickets = [d for d in store.rows("rescue_dispatch") if d["风险评估ID"] == r8]
        assert len(tickets) == 1, "同一风险点重复邀约不得生成第二张资格单"

    def test_invite_rejects_non_high_risk(self, client):
        # RISK-0002（id=2）为风险可控，不在候办范围。
        resp = client.post("/api/rescue-dispatch/invite", json={"risk_id": 2})
        assert resp.json()["ok"] is False

    def test_single_active_dispatch_per_risk_point(self, client):
        r8 = _risk_id(client, "R8")
        client.post("/api/rescue-dispatch/invite", json={"risk_id": r8})
        client.post("/api/rescue-dispatch/invite", json={"risk_id": r8})
        from app.store import store
        active = [
            d for d in store.rows("rescue_dispatch")
            if d["风险评估ID"] == r8 and d["状态"] in ("待应答", "已出车", "已抵达")
        ]
        assert len(active) == 1, "同一个风险点只能有一项有效出勤安排"


class TestDepartureAndSigning:
    def test_rescue_cannot_start_before_departure(self, client):
        r8 = _risk_id(client, "R8")
        ticket = client.post("/api/rescue-dispatch/invite", json={"risk_id": r8}).json()["entry"]
        from app.store import store
        rescue = next(
            r for r in store.rows("emergency_rescue")
            if r.get("资格单编号") == ticket["救护资格单编号"]
        )
        blocked = client.post(
            f"/api/emergency_rescue/{rescue['id']}/actions", json={"action": "开始救护"}
        ).json()
        assert blocked["ok"] is False
        assert "出车" in blocked["message"]

    def test_ground_report_cannot_close_risk_while_ticket_pending(self, client):
        r8 = _risk_id(client, "R8")
        client.post("/api/rescue-dispatch/invite", json={"risk_id": r8})
        # 救护班尚未出发，地面警戒回报不能把仍悬在路口的断枝算作已处理。
        blocked = client.post(
            f"/api/risk_assess/{r8}/actions", json={"action": "处置完成"}
        ).json()
        assert blocked["ok"] is False
        assert "不能将仍悬在现场的隐患算作已处理" in blocked["message"]

    def test_depart_then_rescue_can_start_and_no_double_dispatch(self, client):
        r8 = _risk_id(client, "R8")
        ticket = client.post("/api/rescue-dispatch/invite", json={"risk_id": r8}).json()["entry"]
        departed = client.post(
            f"/api/rescue-dispatch/{ticket['id']}/depart",
            json={"driver": "路救驾", "vehicle": "救护-甲01"},
        ).json()
        assert departed["ok"] is True
        assert departed["entry"]["状态"] == "已出车"
        assert departed["entry"]["司机"] == "路救驾"
        assert departed["entry"]["实际现场"] == "云栖步道东口路口"

        # 已出发的救护班不得再被派一遍。
        again = client.post(f"/api/rescue-dispatch/{ticket['id']}/depart", json={}).json()
        assert again["ok"] is False
        assert "不能重复派车" in again["message"]

        from app.store import store
        rescue = next(
            r for r in store.rows("emergency_rescue")
            if r.get("资格单编号") == ticket["救护资格单编号"]
        )
        started = client.post(
            f"/api/emergency_rescue/{rescue['id']}/actions", json={"action": "开始救护"}
        ).json()
        assert started["ok"] is True
        assert started["entry"]["status"] == "救护中"


class TestEnRouteReassignment:
    def _enroute_ticket(self, client):
        r8 = _risk_id(client, "R8")
        ticket = client.post("/api/rescue-dispatch/invite", json={"risk_id": r8}).json()["entry"]
        client.post(
            f"/api/rescue-dispatch/{ticket['id']}/depart",
            json={"driver": "路救驾", "vehicle": "救护-甲01"},
        )
        return ticket

    def test_completed_risk_keeps_ticket_and_adds_closure(self, client):
        ticket = self._enroute_ticket(client)
        r8 = ticket["风险评估ID"]
        # 救护车已出发未抵达时，R8 处置完成。
        done = client.post(
            f"/api/risk_assess/{r8}/actions", json={"action": "处置完成"}
        ).json()
        assert done["ok"] is True
        assert done["entry"]["status"] == "已处置"

        # 资格单按处置对象保留，不被删除，追加闭环记录。
        detail = client.get(f"/api/rescue-dispatch/{ticket['id']}").json()
        assert detail["状态"] == "已出车"
        assert any(c["结果"] == "风险单处置完成" for c in detail["闭环记录"])

        # 候办视图仍保留该在途出勤，地面回报无法悄悄核销。
        data = client.get("/api/rescue-dispatch/worklist").json()
        tracked = [
            item for item in data["items"]
            if item["risk"]["评估编号"] == "R8"
        ]
        assert tracked and tracked[0]["in_progress"] is True

    def test_reassign_within_authorized_range(self, client):
        ticket = self._enroute_ticket(client)
        r8 = ticket["风险评估ID"]
        # 救护车已出发未抵达时 R8 处置完成，同巡护范围 R9 升高。
        client.post(f"/api/risk_assess/{r8}/actions", json={"action": "处置完成"})
        r9 = _risk_id(client, "R9")
        resp = client.post(
            f"/api/rescue-dispatch/{ticket['id']}/reassign",
            json={"risk_id": r9, "reason": "R8处置完成，R9倒伏风险升高"},
        ).json()
        assert resp["ok"] is True
        updated = resp["entry"]
        assert updated["风险评估ID"] == r9
        assert updated["评估编号"] == "R9"
        # 原司机、原救护班继续负责，授权范围不变，实际现场已回传到 R9。
        assert updated["司机"] == "路救驾"
        assert updated["授权范围"] == "云栖步道A段"
        assert updated["实际现场"] == "云栖步道西口林缘"
        # 原处置对象 R8 保留在改派记录中可查。
        assert any(h["评估编号"] == "R8" for h in updated["改派记录"])

        # 候办视图按处置对象保留风险单：R8 已处置、资格单已接续改派，仍然列出。
        data = client.get("/api/rescue-dispatch/worklist").json()
        r8_item = next(item for item in data["items"] if item["risk"]["评估编号"] == "R8")
        assert r8_item["risk"]["status"] == "已处置"
        assert r8_item["in_progress"] is False
        assert r8_item["dispatch_history"], "R8 的资格单历史必须保留可查"
        # R9 成为该救护班当前的有效出勤安排。
        r9_item = next(item for item in data["items"] if item["risk"]["评估编号"] == "R9")
        assert r9_item["in_progress"] is True
        assert r9_item["dispatch"]["id"] == ticket["id"]

    def test_reassign_rejects_outside_range(self, client):
        ticket = self._enroute_ticket(client)
        from app.store import store
        with store.edit("risk_assess"):
            rows = store.rows("risk_assess")
            foreign = {
                "id": max(int(r["id"]) for r in rows) + 1,
                "status": "风险较高", "pending": True, "abnormal": True,
                "评估编号": "R10", "古树编号": "TREE-0001",
                "倒伏风险": "高", "折枝风险": "低", "雷击风险": "低", "风灾风险": "高",
                "评估人": "韩评估", "评估日期": "2026-12-07",
                "紧急度": "高", "巡护范围": "北坡独立段", "风险位置": "北坡",
                "回报来源": "地面警戒回报",
            }
            rows.append(foreign)
        resp = client.post(
            f"/api/rescue-dispatch/{ticket['id']}/reassign",
            json={"risk_id": foreign["id"]},
        ).json()
        assert resp["ok"] is False
        assert "授权的巡护范围" in resp["message"]

    def test_reassign_blocked_when_target_already_staffed(self, client):
        ticket = self._enroute_ticket(client)
        r9 = _risk_id(client, "R9")
        # 先给 R9 派出另一辆救护车。
        other = client.post("/api/rescue-dispatch/invite", json={"risk_id": r9}).json()["entry"]
        client.post(f"/api/rescue-dispatch/{other['id']}/depart", json={})
        # R8 的在途救护班不能再改派给已有人负责的 R9。
        resp = client.post(
            f"/api/rescue-dispatch/{ticket['id']}/reassign", json={"risk_id": r9}
        ).json()
        assert resp["ok"] is False
        assert "已有有效出勤安排" in resp["message"]

    def test_reassign_only_when_enroute(self, client):
        r8 = _risk_id(client, "R8")
        ticket = client.post("/api/rescue-dispatch/invite", json={"risk_id": r8}).json()["entry"]
        r9 = _risk_id(client, "R9")
        # 尚未出车，不允许接续改派。
        resp = client.post(
            f"/api/rescue-dispatch/{ticket['id']}/reassign", json={"risk_id": r9}
        ).json()
        assert resp["ok"] is False
        assert "已出车、未抵达" in resp["message"]


class TestHandoverAndCloseout:
    def test_handover_after_r8_closed_still_flags_r9(self, client):
        r8 = _risk_id(client, "R8")
        r9 = _risk_id(client, "R9")
        ticket = client.post("/api/rescue-dispatch/invite", json={"risk_id": r8}).json()["entry"]
        client.post(f"/api/rescue-dispatch/{ticket['id']}/depart", json={})
        client.post(f"/api/risk_assess/{r8}/actions", json={"action": "处置完成"})
        client.post(
            f"/api/rescue-dispatch/{ticket['id']}/reassign", json={"risk_id": r9}
        )

        # 改派后 R9 已有有效出勤，交班记录不再把 R9 列为“仍需派人”。
        handover = client.get("/api/rescue-dispatch/handover").json()
        codes = {item["评估编号"] for item in handover["items"]}
        assert "R8" not in codes
        assert "R9" not in codes

    def test_r9_needs_dispatch_before_reassign(self, client):
        r8 = _risk_id(client, "R8")
        ticket = client.post("/api/rescue-dispatch/invite", json={"risk_id": r8}).json()["entry"]
        client.post(f"/api/rescue-dispatch/{ticket['id']}/depart", json={})
        client.post(f"/api/risk_assess/{r8}/actions", json={"action": "处置完成"})
        # 此时 R9 尚未被接续安排，交班记录必须指出 R9 仍需派人。
        handover = client.get("/api/rescue-dispatch/handover").json()
        codes = {item["评估编号"] for item in handover["items"]}
        assert "R9" in codes

    def test_dispatch_detail_refresh_shows_driver_and_responsibility(self, client):
        r8 = _risk_id(client, "R8")
        r9 = _risk_id(client, "R9")
        ticket = client.post("/api/rescue-dispatch/invite", json={"risk_id": r8}).json()["entry"]
        client.post(
            f"/api/rescue-dispatch/{ticket['id']}/depart",
            json={"driver": "路救驾", "vehicle": "救护-甲01"},
        )
        client.post(f"/api/risk_assess/{r8}/actions", json={"action": "处置完成"})
        client.post(
            f"/api/rescue-dispatch/{ticket['id']}/reassign", json={"risk_id": r9}
        )
        # 应急救护侧刷新派工详情，核对原司机继续前往 R9，出勤责任可查。
        detail = client.get(f"/api/rescue-dispatch/{ticket['id']}").json()
        assert detail["司机"] == "路救驾"
        assert detail["评估编号"] == "R9"
        assert detail["实际现场"] == "云栖步道西口林缘"
        assert detail["状态"] in ("已出车", "已抵达")

    def test_site_report_and_close(self, client):
        r8 = _risk_id(client, "R8")
        ticket = client.post("/api/rescue-dispatch/invite", json={"risk_id": r8}).json()["entry"]
        client.post(f"/api/rescue-dispatch/{ticket['id']}/depart", json={})
        reported = client.post(
            f"/api/rescue-dispatch/{ticket['id']}/site",
            json={"site": "云栖步道东口路口北侧警戒区"},
        ).json()
        assert reported["ok"] is True
        assert reported["entry"]["实际现场"] == "云栖步道东口路口北侧警戒区"

        client.post(f"/api/rescue-dispatch/{ticket['id']}/arrive")
        closed = client.post(f"/api/rescue-dispatch/{ticket['id']}/close").json()
        assert closed["ok"] is True
        assert closed["entry"]["状态"] == "已收班"

        # 收班后该风险点不再有有效出勤，可以重新办理。
        from app.services.rescue_dispatch import dispatch_service
        assert dispatch_service.active_dispatch_for_risk(r8) is None
