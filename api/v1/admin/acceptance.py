# -*- coding: utf-8 -*-
"""验收批次列表（T63 分版本，2026-12-11 用户立项）——验收文档按批次拆分后，
后台「验收规范」页的列表数据源。

- GET /admin/acceptance/list：docs/acceptance/ 全部批次 + 状态徽章口径
  （✅ 已验收 = tag 早于或等于 stable 已放量版本 tag / ⏳ 待验收 = 之后——
  攒批部署口径（2026-12-11 用户定版）：一次部署覆盖自上次放量以来全部
  已交付批次，待验收清单 = 累积批次并集）
- 状态动态计算不写文件（放量后全部自动变「已验收」）；清单内容本身走
  agents 公开端点 `/api/v1/agents/acceptance-<tag>.md`（agent_docs 目录查表）
"""
import os

from fastapi import APIRouter, Request

from utils.data_path import root_path

router = APIRouter(prefix="/acceptance", tags=["admin-acceptance"])

_ACCEPTANCE_DIR = "docs/acceptance"


def list_acceptance_files() -> list:
    """docs/acceptance/ 下批次文件名（不含 README，字典序=交付序）。
    目录列举即白名单——用户输入 tag 只能命中真实存在的文件名，路径由后端
    拼接，天然防穿越（与 agent_docs 目录查表同口径）。"""
    try:
        names = [n for n in os.listdir(os.path.join(root_path(), _ACCEPTANCE_DIR))
                 if n.endswith(".md") and n != "README.md"]
    except OSError:
        return []
    return sorted(names)


@router.get("/list")
def acceptance_list(request: Request):
    from api.v1.middleware import require_admin
    require_admin(request)
    # 函数内导入：release._HTML_ROOT 在测试里 monkeypatch+reload 换目录，
    # 顶层 import 会拿旧模块对象
    from api.v1.admin.release import _meta_of
    stable_tag = _meta_of("stable")[1]
    # stable 无 tag（旧构建升级过渡期）→ 全部待验收；首次放量后即自动对齐
    files = [{"tag": n[:-3],
              "status": "accepted" if (stable_tag and n[:-3] <= stable_tag) else "pending"}
             for n in list_acceptance_files()]
    return {"files": files, "stable_tag": stable_tag}
