"""Network-harassment advice gives practical steps immediately and advances on follow-up."""

from app.services.publication_actions import publication_help, publication_steps


def test_first_answer_includes_reporting_and_follow_up_channel():
    question = "有人在群里造谣，已经截图了，我该怎么办？"
    assert publication_help(question)
    step, prompt = publication_steps(question, set())
    assert "保留" in step
    assert "向平台投诉" in step
    assert "12377" in step
    assert prompt == "现在还能看到原帖吗，还是只剩转发的内容？"


def test_deleted_post_and_shared_copy_have_separate_actions():
    step, _ = publication_steps("有人把我的照片发网上，原帖已经删了，同事收到转发，我怎么办？", set())
    assert "先查还在传播的副本" in step
    assert "逐条举报" in step
    assert "公开评论" not in step


def test_platform_rejection_advances_to_review_and_official_report():
    step, _ = publication_steps("原帖还在，我向平台投诉了，平台驳回，我怎么办？", set())
    assert "申请复核" in step
    assert "12377" in step
    assert "受理编号" in step


def test_review_rejection_points_to_actual_remedy_and_preserves_safety():
    step, _ = publication_steps("有人泄露我住址，我投诉过，申请复核也驳回了，还受到威胁", set())
    assert "先确保人身安全" in step
    assert "法律服务中心" in step
    assert "澄清或赔偿" in step


def test_steps_are_numbered_large_enough_to_scan():
    step, _ = publication_steps("有人在群里发我照片和住址，我该怎么办？", set())
    assert "\n\n2. **" in step
