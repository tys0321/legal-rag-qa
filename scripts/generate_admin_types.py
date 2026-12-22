"""从后台 GET 响应的 OpenAPI 模型生成 TypeScript，离线检查契约漂移。"""
from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "frontend" / "src" / "api" / "admin.generated.ts"
sys.path.insert(0, str(ROOT / "backend"))

from app.main import app  # noqa: E402

# 仅生成已有 response_model 的接口，保留页面现有的类型名称。
ENDPOINTS = {
    "access": "AdminAccess", "users": "AdminUserList", "stats": "AdminStats",
    "dashboard": "DashboardData", "status": "SystemStatus",
    "feedbacks": "FeedbackListResult", "feedbacks/{feedback_id}": "FeedbackDetail",
}
PRIMITIVES = {"string": "string", "integer": "number", "number": "number",
              "boolean": "boolean", "null": "null"}


def render() -> str:
    schema = app.openapi()
    models = schema["components"]["schemas"]
    names = {"FeedbackAdminItem": "FeedbackItem"}
    for path, alias in ENDPOINTS.items():
        get = schema["paths"]["/api/admin/" + path]["get"]
        response = get["responses"]["200"]["content"]["application/json"]["schema"]
        names[response["$ref"].split("/")[-1]] = alias

    def ts(field: dict) -> str:
        if "$ref" in field:
            model = field["$ref"].split("/")[-1]
            return names.setdefault(model, model)
        if "anyOf" in field:
            return " | ".join(ts(option) for option in field["anyOf"])
        if field.get("type") == "array":
            return f"Array<{ts(field['items'])}>"
        if field.get("type") in PRIMITIVES and "enum" not in field:
            return PRIMITIVES[field["type"]]
        raise ValueError(f"暂不支持的后台响应结构 {field}")

    output = ["// 由 python scripts/generate_admin_types.py 生成，请勿直接修改。"]
    done = set()
    while remaining := sorted(names.keys() - done):
        for model in remaining:
            item = models[model]
            output.extend(["", f"export interface {names[model]} {{"])
            for key, field in item["properties"].items():
                optional = "" if key in item.get("required", []) else "?"
                output.append(f"  {key}{optional}: {ts(field)};")
            output.append("}")
            done.add(model)
    return "\n".join(output) + "\n"


if __name__ == "__main__":
    data = render()
    if "--check" in sys.argv:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != data:
            raise SystemExit("后台类型已变化，请运行 python scripts/generate_admin_types.py")
    else:
        OUTPUT.write_text(data, encoding="utf-8")
    print(f"OK {OUTPUT.name}")
