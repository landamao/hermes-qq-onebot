"""NapCat QQ 适配器插件入口 — 导出 register 函数。"""
import os

# 一般人不会使用这个，若使用了，给出提示
if (a := os.environ.get("NAPCAT_ALLOW_ALL_QQS", "").lower()) in ("yes", "true", "y", "1", "on"):
    print(
        f"\033[33m\n检测到环境变量 NAPCAT_ALLOW_ALL_QQS={a}，"
        "若需允许所有用户请使用 NAPCAT_ALLOWED_QQS='*'，此环境变量将被忽略\033[0m\n"
    )

os.environ.setdefault("NAPCAT_ALLOW_ALL_QQS", "1") # 设置为1以使用插件已有自己的过滤，不被网关拦截

if (b := os.environ.get("NAPCAT_ALLOW_ALL_QQS", "1").lower()) not in ("yes", "true", "y", "1", "on"):
    print(
        f"\033[33m\n检测到环境变量 NAPCAT_ALLOW_ALL_QQS={b}，将禁用允许所有用户，"
        "若配置了 allowed_qqs='*' 将不会生效\033[0m\n"
    )

from .adapter import register
__all__ = ["register"]