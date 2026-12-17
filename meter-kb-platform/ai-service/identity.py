"""从后端透传的请求头还原已登录用户（JWT 已在 Spring Security 校验）。"""

from urllib.parse import unquote

from fastapi import Header

from meter_kb.skills import Principal


def current_principal(
    x_user_id: str = Header(default=""),
    x_username: str = Header(default=""),
    x_user_role: str = Header(default="USER"),
    x_user_department: str = Header(default=""),
) -> Principal:
    return Principal(
        user_id=x_user_id,
        username=unquote(x_username),
        role=(x_user_role or "USER").upper(),
        department=unquote(x_user_department),
    )
