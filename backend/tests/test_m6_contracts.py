"""合同审查：已开放，返回备忘录草稿。"""
from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient


def test_failed_review_keeps_full_input_and_does_not_save(tool_client: TestClient):
    text = "甲" * 19996 + "末条约定"
    with (
        patch("app.services.contract_review.get_store") as store,
        patch("app.services.contract_review.chat", side_effect=RuntimeError("offline")) as model,
        patch("app.api.contracts_api.save_record") as save,
        patch("app.api.contracts_api.link_record") as link,
    ):
        store.return_value.search.return_value = []
        resp = tool_client.post("/api/contracts/review", json={"title": "示例", "text": text})
        assert resp.status_code == 200
        assert "末条约定" in str(model.call_args)
        body = resp.json()
        assert not body["available"] and body["status"] == "fallback" and not body["findings"]
        assert not body.get("record_id")
        save.assert_not_called()
        link.assert_not_called()
        assert tool_client.post("/api/contracts/review", json={"title": "示例", "text": "   "}).status_code == 422



def test_status_open(tool_client: TestClient) -> None:
    resp = tool_client.get("/api/contracts/review/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["available"] is True
    assert body["status"] == "active"


def test_review_returns_draft(tool_client: TestClient) -> None:
    md = """## 风险点
- 违约金过高

## 法规对照
对照 [1]

## 审查备忘录
建议律师复核

## 免责声明
须律师审核
"""
    hits = [
        {
            "id": "d1#0",
            "doc_id": "d1",
            "title": "中华人民共和国民法典",
            "category": "法律",
            "article": "第五百八十五条",
            "page": 1,
            "text": "约定的违约金过分高于造成的损失的，人民法院或者仲裁机构可以根据当事人的请求予以适当减少。",
            "score": 0.8,
        }
    ]
    with (
        patch("app.services.contract_review.get_store") as store,
        patch("app.services.contract_review.chat", return_value=md),
    ):
        store.return_value.search.return_value = hits
        resp = tool_client.post(
            "/api/contracts/review",
            json={"title": "租赁合同", "text": "甲方乙方约定租金与违约金。", "focus": "违约金"},
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "active"
    findings = body["findings"]
    assert findings
    # 条款级结构：dict；兼容旧字符串
    def _has_违约金(item) -> bool:
        if isinstance(item, str):
            return "违约金" in item
        if isinstance(item, dict):
            return "违约金" in (item.get("risk") or "") + (item.get("clause") or "")
        return False

    assert any(_has_违约金(x) for x in findings)
    assert body["sources"]
