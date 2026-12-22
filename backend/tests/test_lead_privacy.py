"""案源访问及脱敏范围，不访问真实用户、数据库。"""
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from app.api import leads_api
from app.core.errors import AppError
from app.repositories import leads, lawyers
from app.schemas.lead import LeadCreateRequest
from app.services import matters

LEAD = {
    "id": 101, "user_id": 1, "title": "私人标题", "summary": "私人摘要",
    "status": "open", "scene": "房屋租赁", "region": "北京市",
    "contact_masked": "123****8888", "virtual_number": "号码", "firm_visible": True,
}

CREATE_FIELDS = dict(title="租房咨询", summary="押金如何处理", scene="房屋租赁",
                     region="北京市", contact="13812345678")


@pytest.fixture(autouse=True)
def mock_access(monkeypatch):
    monkeypatch.setattr(lawyers, "is_admin_user", lambda uid: uid == 3)
    monkeypatch.setattr(lawyers, "get_profile", lambda uid: {
        4: {"status": "pending", "profession": "lawyer"},
        5: {"status": "approved", "profession": "lawyer"},
        6: {"status": "approved", "profession": "judge"},
        7: {"status": "pending", "profession": "prosecutor"},
    }.get(uid))
    monkeypatch.setattr(leads, "list_for_lawyer", Mock(return_value=[LEAD]))
    monkeypatch.setattr(leads, "list_open_plaza", Mock(return_value=[LEAD]))


def plaza(user):
    return leads_api.list_leads(scope="plaza", user=user, scene=None, region=None).items[0]


@pytest.mark.parametrize("uid", [2, 6, 7])
def test_plaza_requires_lawyer_approval(uid):
    user = {"id": uid, "role": "user"}
    with pytest.raises(AppError) as exc:
        plaza(user)
    assert exc.value.status_code == 403
    assert not leads.can_view_lead(user, LEAD)


@pytest.mark.parametrize("user", [{"id": 3, "role": "admin"}, {"id": 5, "role": "lawyer"}])
def test_full_plaza_and_open_detail(user):
    assert plaza(user).title == LEAD["title"]
    assert leads.can_view_lead(user, LEAD)


def test_pending_anonymous_without_detail():
    pending = {"id": 4, "role": "user"}
    result = plaza(pending)
    assert result.scene == LEAD["scene"] and result.region == LEAD["region"]
    assert result.id != LEAD["id"] and result.user_id == 0
    assert not any((result.title, result.summary, result.virtual_number, result.contact_masked, result.events))
    assert not leads.can_view_lead(pending, LEAD)


def test_owner_claimer_and_authorized_firm_member(monkeypatch):
    monkeypatch.setattr(leads.firm_repo, "same_firm", lambda uid, other: (uid, other) == (8, 5))
    claimed = dict(LEAD, status="claimed", claimed_by=5)
    for user_id in (1, 5, 8):
        assert leads.can_view_lead({"id": user_id}, claimed)
    assert not leads.can_view_lead({"id": 8}, dict(claimed, firm_visible=False))
    assert not leads.can_view_lead({"id": 9}, claimed)


def test_publish_masks_private_numbers_before_persisting(monkeypatch):
    write = Mock(return_value=Mock(lastrowid=101))
    monkeypatch.setattr(leads.db, "execute", write)
    monkeypatch.setattr(leads, "add_event", Mock())
    monkeypatch.setattr(leads, "get_lead", Mock(return_value=LEAD))
    leads.create_lead(1, title="咨询 138-1234-5678", summary="证件11010519910101234X，电话13812345678",
                      scene="劳动用工", region="北京市", contact="13812345678", publish=True)
    _, params = write.call_args.args
    assert "138-1234-5678" not in params[3]
    assert "13812345678" not in params[4] and "11010519910101234X" not in params[4]
    assert "咨询" in params[3] and "证件" in params[4]


@pytest.mark.parametrize(("params", "expected"), [
    ({}, "draft"), ({"publish": False}, "draft"), ({"publish": True}, "open"),
])
def test_publish_requires_explicit_true_in_request_and_repository(monkeypatch, params, expected):
    assert LeadCreateRequest(**CREATE_FIELDS, **params).publish is (expected == "open")
    write = Mock(return_value=Mock(lastrowid=101))
    event = Mock()
    monkeypatch.setattr(leads.db, "execute", write)
    monkeypatch.setattr(leads, "add_event", event)
    monkeypatch.setattr(leads, "get_lead", Mock(return_value=LEAD))
    leads.create_lead(1, **CREATE_FIELDS, **params)
    assert write.call_args.args[1][5] == expected
    assert any(call.args[2] == "published" for call in event.call_args_list) is (expected == "open")


@pytest.mark.parametrize("value", ["true", 1, "yes", None])
def test_coercible_publish_values_rejected(value):
    with pytest.raises(ValidationError):
        LeadCreateRequest(**CREATE_FIELDS, publish=value)


@pytest.mark.parametrize("changed", [False, True])
def test_cancel_only_if_still_open(monkeypatch, changed):
    event = Mock()
    write = Mock(return_value=Mock(rowcount=int(changed)))
    monkeypatch.setattr(leads.db, "execute", write)
    monkeypatch.setattr(leads, "add_event", event)
    monkeypatch.setattr(leads, "get_lead", Mock(side_effect=[LEAD, dict(LEAD, status="cancelled")]))
    if changed:
        assert leads.set_status(101, 1, "cancelled")["status"] == "cancelled"
        event.assert_called_once_with(101, 1, "status", "open->cancelled")
    else:
        with pytest.raises(ValueError, match="状态已变化"):
            leads.set_status(101, 1, "cancelled")
        event.assert_not_called()
    sql, params = write.call_args.args
    assert "WHERE id = ? AND status = ?" in sql
    assert params == ("cancelled", 101, "open")


def test_status_change_requires_authorization_even_when_noop(monkeypatch):
    monkeypatch.setattr(leads, "get_lead", Mock(return_value=LEAD))
    with pytest.raises(PermissionError):
        leads.set_status(LEAD["id"], 2, "open")


def test_convert_only_own_claim_using_original_fields(monkeypatch):
    claimed = dict(LEAD, claimed_by=5, status="claimed")
    monkeypatch.setattr(leads, "get_lead", Mock(return_value=claimed))
    exists = Mock(return_value=False)
    create = Mock(side_effect=lambda user_id, **fields: fields)
    monkeypatch.setattr(matters.repo, "has_lead_matter", exists)
    monkeypatch.setattr(matters.repo, "create_matter", create)
    for uid in (2, 3, 4, 6):
        with pytest.raises(AppError):
            matters.create_from_lead(uid, 101)
    saved = matters.create_from_lead(5, 101)
    assert saved == {
        "title": LEAD["title"], "cause": LEAD["scene"], "role_mode": "lawyer",
        "meta": {"lead_id": 101, "lead_summary": LEAD["summary"]},
    }
    exists.return_value = True
    with pytest.raises(AppError) as exc:
        matters.create_from_lead(5, 101)
    assert exc.value.status_code == 409
    create.assert_called_once()
    with pytest.raises(AppError):
        matters.check_lead_binding(saved, {"meta": {"lead_id": 99}})
    with pytest.raises(AppError):
        matters.check_lead_binding(saved, {"role_mode": "judge"})
    matters.check_lead_binding(saved, {"title": "自定义标题"})
