"""
Webhook 通知模块
支持平台: Telegram / 钉钉自定义机器人 / 企业微信群机器人
"""

import hashlib
import hmac
import base64
import time
import json
import urllib.parse
import logging
from datetime import datetime, timedelta, timezone

import requests as _requests

from src.services.proxy import build_requests_proxies, get_request_proxy

logger = logging.getLogger(__name__)
UTC_PLUS_8 = timezone(timedelta(hours=8))
NOTIFICATION_TIME_LABEL = "通知时间"
KEEPALIVE_TIME_LABEL = "保活时间"


# ── 公共入口 ─────────────────────────────────────────────────
def send_webhook(title: str, body: str, cfg: dict, force: bool = False) -> dict:
    """
    根据配置发送 Webhook 通知。

    Parameters
    ----------
    title : str   通知标题
    body  : str   通知正文（纯文本，每行一行）
    cfg   : dict  完整应用配置 (从 config.json 读取)

    Returns
    -------
    dict  {"ok": bool, "detail": str}
    """
    if not force and not cfg.get("webhook_enabled"):
        return {"ok": False, "detail": "Webhook 未启用"}

    platforms_raw = cfg.get("webhook_type", [])
    if isinstance(platforms_raw, str):
        platforms = [platforms_raw.strip().lower()] if platforms_raw.strip() else []
    elif isinstance(platforms_raw, list):
        platforms = [str(p).strip().lower() for p in platforms_raw if str(p).strip()]
    else:
        platforms = []

    if not platforms:
        return {"ok": False, "detail": "未配置推送平台"}

    body = _append_notification_time(body)

    dispatch = {
        "telegram": _send_telegram,
        "dingtalk": _send_dingtalk,
        "wxwork":   _send_wxwork,
    }

    results = []
    for platform in platforms:
        handler = dispatch.get(platform)
        if handler is None:
            results.append({"ok": False, "detail": f"不支持的平台: {platform}"})
            continue

        try:
            results.append(handler(title, body, cfg))
        except Exception as exc:
            logger.exception(f"Webhook {platform} 发送异常")
            results.append({"ok": False, "detail": str(exc)})

    success_count = sum(1 for r in results if r.get("ok"))
    return {
        "ok": success_count > 0,
        "detail": str([r.get("detail") for r in results])
    }


# ── Telegram ─────────────────────────────────────────────────
def _send_telegram(title: str, body: str, cfg: dict) -> dict:
    bot_token = (cfg.get("webhook_tg_token") or "").strip()
    chat_id = (cfg.get("webhook_tg_chat_id") or "").strip()
    if not bot_token or not chat_id:
        return {"ok": False, "detail": "Telegram Bot Token 或 Chat ID 未配置"}

    text = f"*{_tg_escape(title)}*\n\n{_tg_escape(body)}"
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    proxy = _get_proxy(cfg)
    resp = _requests.post(
        url,
        json={"chat_id": chat_id, "text": text, "parse_mode": "MarkdownV2"},
        proxies=proxy,
        timeout=15,
    )
    data = resp.json()
    if data.get("ok"):
        return {"ok": True, "detail": "Telegram 推送成功"}
    return {"ok": False, "detail": data.get("description", "未知错误")}


def _tg_escape(text: str) -> str:
    """MarkdownV2 需要转义的特殊字符"""
    special = r"_*[]()~`>#+-=|{}.!"
    out = []
    for ch in text:
        if ch in special:
            out.append("\\")
        out.append(ch)
    return "".join(out)


# ── 钉钉 ─────────────────────────────────────────────────────
def _send_dingtalk(title: str, body: str, cfg: dict) -> dict:
    webhook_url = (cfg.get("webhook_ding_url") or "").strip()
    if not webhook_url:
        return {"ok": False, "detail": "钉钉 Webhook URL 未配置"}

    secret = (cfg.get("webhook_ding_secret") or "").strip()
    if secret:
        timestamp = str(round(time.time() * 1000))
        string_to_sign = f"{timestamp}\n{secret}"
        hmac_code = hmac.new(
            secret.encode("utf-8"),
            string_to_sign.encode("utf-8"),
            digestmod=hashlib.sha256,
        ).digest()
        sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))
        webhook_url += f"&timestamp={timestamp}&sign={sign}"

    md_body = _body_to_markdown(body)
    payload = {
        "msgtype": "markdown",
        "markdown": {
            "title": title,
            "text": f"### {title}\n\n{md_body}",
        },
    }
    proxy = _get_proxy(cfg)
    resp = _requests.post(webhook_url, json=payload, proxies=proxy, timeout=15)
    data = resp.json()
    if data.get("errcode") == 0:
        return {"ok": True, "detail": "钉钉推送成功"}
    return {"ok": False, "detail": data.get("errmsg", "未知错误")}


# ── 企业微信 ──────────────────────────────────────────────────
def _send_wxwork(title: str, body: str, cfg: dict) -> dict:
    webhook_url = (cfg.get("webhook_wxwork_url") or "").strip()
    if not webhook_url:
        return {"ok": False, "detail": "企业微信 Webhook URL 未配置"}

    md_body = _body_to_markdown(body)
    payload = {
        "msgtype": "markdown",
        "markdown": {
            "content": f"### {title}\n\n{md_body}",
        },
    }
    proxy = _get_proxy(cfg)
    resp = _requests.post(webhook_url, json=payload, proxies=proxy, timeout=15)
    data = resp.json()
    if data.get("errcode") == 0:
        return {"ok": True, "detail": "企业微信推送成功"}
    return {"ok": False, "detail": data.get("errmsg", "未知错误")}


# ── 工具 ──────────────────────────────────────────────────────
def _get_proxy(cfg: dict) -> dict | None:
    return build_requests_proxies(get_request_proxy(cfg))


def _body_to_markdown(body: str) -> str:
    """将纯文本 body 转换为 Markdown 格式，确保在钉钉/企业微信中正确换行。

    钉钉和企业微信的 Markdown 渲染器会把单个 \n 当作空格，
    需要两个连续换行 (\n\n) 才能产生段落分隔，
    或者在行尾加两个空格再换行 (soft break)。
    这里采用行尾双空格方式，视觉上更紧凑。
    """
    lines = body.split("\n")
    result = []
    for line in lines:
        stripped = line.rstrip()
        if stripped:
            result.append(stripped + "  ")   # trailing double-space = markdown line break
        else:
            result.append("")                # preserve blank lines as paragraph breaks
    return "\n".join(result)


def _format_utc8_now() -> str:
    return datetime.now(UTC_PLUS_8).strftime("%Y-%m-%d %H:%M:%S")


def _parse_datetime(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        return None

    text = value.strip()
    if not text:
        return None

    normalized = text.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        pass

    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _format_utc8_timestamp(value: object) -> str:
    parsed = _parse_datetime(value)
    if parsed is None:
        return _format_utc8_now() if value in (None, "") else str(value)

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC_PLUS_8)
    else:
        parsed = parsed.astimezone(UTC_PLUS_8)
    return parsed.strftime("%Y-%m-%d %H:%M:%S")


def _append_notification_time(body: str) -> str:
    content = body.rstrip()
    if NOTIFICATION_TIME_LABEL in content:
        return content
    # 兼容旧标签
    if "通知时间(UTC+8)" in content:
        return content
    return f"{content}\n\n{NOTIFICATION_TIME_LABEL}: {_format_utc8_now()}"


def build_keepalive_summary(result: dict, cfg: dict) -> str:
    """
    根据保活结果构建概览正文，用于推送。
    """
    target = cfg.get("keepalive_target_count", 20)
    newly_disabled = result.get("disabled", 0)
    disabled_total = result.get("disabled_total", newly_disabled)
    lines = [
        f"检测账号: {result.get('total_checked', 0)}",
        f"存活: {result.get('alive', 0)}",
        f"失效(401): {result.get('dead_401', 0)}",
        f"限额: {result.get('quota_limited', 0)}",
        f"禁用: 新增 {newly_disabled} / 累计 {disabled_total}",
        f"恢复: {result.get('reenabled', 0)}",
        f"补充注册: {result.get('registered', 0)}",
        f"目标数量: {target}",
    ]
    if result.get("skipped"):
        lines.append(f"跳过: {result['skipped']}")
    lines.append(f"{KEEPALIVE_TIME_LABEL}: {_format_utc8_timestamp(result.get('timestamp'))}")
    return "\n".join(lines)


def should_notify(result: dict) -> bool:
    """
    判断本轮保活结果是否需要推送。
    有异常（401/限额/error）或有补充注册/恢复操作时推送。
    """
    return any([
        result.get("dead_401", 0) > 0,
        result.get("quota_limited", 0) > 0,
        result.get("error", 0) > 0,
        result.get("registered", 0) > 0,
        result.get("reenabled", 0) > 0,
    ])
