import queue
from flask import Blueprint, request, jsonify, Response

from src.utils.config import read_config, write_config, safe_int
from src.utils.account import (
    parse_accounts, write_accounts, delete_token_file,
    export_tokens_zip, count_token_stats, set_local_disabled
)
from src.services.task import (
    start_registration_task, stop_registration_task, get_task_status,
    start_bisync_cpa_task, start_retry_oauth_task
)
from src.services.keepalive import (
    start_keepalive, stop_keepalive, get_keepalive_status, 
    read_keepalive_history, delete_keepalive_history
)
from src.services.cpa_sync import get_cpa_config, build_sync_status, get_dashboard_sync_data
from src.services.singbox import (
    batch_test_nodes, inspect_subscription, parse_subscription, start_singbox, stop_singbox,
    get_status as get_singbox_status,
    get_runtime_node_names,
)
from src.services.singbox_cache import (
    get_cached_node_pool, load_cached_subscription, save_cached_subscription, update_cached_node_health,
)
from src.services.logger import (
    register_subscriber, remove_subscriber, _log_lock,
    list_history_logs, get_history_log, delete_history_log,
    clear_current_log_session, broadcast_log
)
from src.services.proxy import build_requests_proxies, get_request_proxy

api_bp = Blueprint("api_bp", __name__)


def _same_node_tags(left_tags, right_tags):
    return len(left_tags) == len(right_tags) and set(left_tags) == set(right_tags)


def _sanitize_webhook_targets(cfg):
    platforms_raw = cfg.get("webhook_type", [])
    if isinstance(platforms_raw, str):
        platforms = [platforms_raw.strip().lower()] if platforms_raw.strip() else []
    elif isinstance(platforms_raw, list):
        platforms = [str(item).strip().lower() for item in platforms_raw if str(item).strip()]
    else:
        platforms = []

    valid_platforms = []

    if "telegram" in platforms and (cfg.get("webhook_tg_token") or "").strip() and (cfg.get("webhook_tg_chat_id") or "").strip():
        valid_platforms.append("telegram")
    if "dingtalk" in platforms and (cfg.get("webhook_ding_url") or "").strip():
        valid_platforms.append("dingtalk")
    if "wxwork" in platforms and (cfg.get("webhook_wxwork_url") or "").strip():
        valid_platforms.append("wxwork")

    cfg["webhook_type"] = valid_platforms
    return cfg


def _normalize_team_entry(raw_team, existing_team=None):
    team = {}

    if isinstance(existing_team, dict):
        team.update(existing_team)
    if isinstance(raw_team, dict):
        team.update(raw_team)

    team["name"] = str(team.get("name") or "")
    team["account_id"] = str(team.get("account_id") or "")
    team["auth_token"] = str(team.get("auth_token") or "")
    team["session_token"] = str(team.get("session_token") or "")
    team["max_invites"] = safe_int(team.get("max_invites"), 4, minimum=1)
    return team


def _normalize_teams_config(cfg, existing_cfg=None):
    existing_teams = existing_cfg.get("teams", []) if isinstance(existing_cfg, dict) else []
    raw_teams = cfg.get("teams", existing_teams)
    normalized_teams = []

    if isinstance(raw_teams, list):
        for index, raw_team in enumerate(raw_teams):
            if not isinstance(raw_team, dict):
                continue

            existing_team = existing_teams[index] if index < len(existing_teams) and isinstance(existing_teams[index], dict) else None
            normalized_teams.append(_normalize_team_entry(raw_team, existing_team))

    if not normalized_teams:
        legacy_auth = str(cfg.get("team_auth_token") or "")
        legacy_session = str(cfg.get("team_session_token") or "")
        if legacy_auth or legacy_session:
            normalized_teams.append(_normalize_team_entry({
                "name": cfg.get("team_name", ""),
                "account_id": cfg.get("team_account_id", ""),
                "auth_token": legacy_auth,
                "session_token": legacy_session,
                "max_invites": cfg.get("team_max_invites", 4),
            }))

    cfg["teams"] = normalized_teams
    cfg["team_auth_token"] = normalized_teams[0]["auth_token"] if normalized_teams else ""
    cfg["team_session_token"] = normalized_teams[0]["session_token"] if normalized_teams else ""
    return cfg


def _api_success(data=None, message="ok", code=0):
    payload = {
        "success": True,
        "ok": True,
        "code": code,
        "message": message,
    }
    if data is not None:
        payload["data"] = data
    return jsonify(payload)


def _parse_positive_int_field(payload, key, label):
    value = payload.get(key, 1)
    if isinstance(value, str):
        value = value.strip()
    if value in (None, ""):
        raise ValueError(f"{label} 不能为空")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} 必须是正整数") from exc
    if parsed <= 0:
        raise ValueError(f"{label} 必须大于 0")
    return parsed


def _normalize_keepalive_config(cfg):
    probe_usage = cfg.get("keepalive_probe_usage")
    probe_enabled = cfg.get("keepalive_probe_enabled")

    if isinstance(probe_usage, bool):
        normalized = probe_usage
    elif isinstance(probe_enabled, bool):
        normalized = probe_enabled
    else:
        return cfg

    cfg["keepalive_probe_usage"] = normalized
    cfg["keepalive_probe_enabled"] = normalized
    return cfg


def _normalize_config_payload(cfg, existing_cfg=None):
    normalized = dict(cfg)
    normalized = _sanitize_webhook_targets(normalized)
    normalized = _normalize_keepalive_config(normalized)
    normalized = _normalize_teams_config(normalized, existing_cfg=existing_cfg)
    return normalized

@api_bp.route("/config", methods=["GET"])
def get_config_api():
    config = read_config()
    config = _normalize_config_payload(config, existing_cfg=config)
    return _api_success({"config": config}, message="config fetched")

@api_bp.route("/config", methods=["POST"])
def save_config_api():
    incoming = request.get_json(force=True) or {}
    existing = read_config()
    cfg = {**existing, **incoming}
    cfg = _normalize_config_payload(cfg, existing_cfg=existing)
    write_config(cfg)
    saved_config = read_config()
    saved_config = _normalize_config_payload(saved_config, existing_cfg=cfg)
    return _api_success({"config": saved_config}, message="config saved")

@api_bp.route("/start", methods=["POST"])
def start_task_api():
    body = request.get_json(force=True) or {}
    try:
        count = _parse_positive_int_field(body, "count", "注册数量")
        workers = _parse_positive_int_field(body, "workers", "并发数")
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    proxy = str(body.get("proxy") or "").strip() or None

    try:
        ok, err = start_registration_task(count, workers, proxy)
    except RuntimeError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    if ok:
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": err}), 409

@api_bp.route("/stop", methods=["POST"])
def stop_task_api():
    stop_registration_task()
    return jsonify({"ok": True})

@api_bp.route("/status", methods=["GET"])
def task_status_api():
    return jsonify(get_task_status())


@api_bp.route("/retry-oauth", methods=["POST"])
def retry_oauth_api():
    """Batch retry OAuth token exchange for all no_codex accounts."""
    cfg = read_config()
    try:
        proxy = get_request_proxy(cfg, require_singbox=True)
    except RuntimeError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400

    accounts = parse_accounts()
    no_codex = [
        {
            "email": a["email"], "password": a["password"],
            "email_password": a.get("email_password", ""),
            "mail_token": a.get("mail_token", ""),
        }
        for a in accounts
        if a.get("oauth_status") in ("oauth=no_codex", "no_codex")
           and a.get("email") and a.get("password")
    ]
    if not no_codex:
        return jsonify({"ok": False, "error": "没有需要重试的 no_codex 账号"}), 400

    ok, err = start_retry_oauth_task(no_codex, proxy=proxy)
    if ok:
        return jsonify({"ok": True, "count": len(no_codex)})
    return jsonify({"ok": False, "error": err}), 409


@api_bp.route("/logs")
def sse_logs_api():
    q = queue.Queue(maxsize=2000)
    register_subscriber(q)

    def stream():
        try:
            while True:
                try:
                    msg = q.get(timeout=30)
                except queue.Empty:
                    yield ": keepalive\n\n"
                    continue
                batch = [msg]
                while len(batch) < 50:
                    try:
                        batch.append(q.get_nowait())
                    except queue.Empty:
                        break
                yield "".join(f"data: {m}\n\n" for m in batch)
        except GeneratorExit:
            pass
        finally:
            remove_subscriber(q)

    return Response(stream(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

@api_bp.route("/logs/history", methods=["GET"])
def log_history_list_api():
    files = list_history_logs()
    items = [{"filename": f} for f in files]
    return jsonify({"ok": True, "items": items})

@api_bp.route("/logs/history/<filename>", methods=["GET"])
def log_history_get_api(filename):
    lines = get_history_log(filename)
    if lines:
        return jsonify({"ok": True, "lines": lines})
    return jsonify({"ok": False, "error": "Not found"}), 404

@api_bp.route("/logs/history/<filename>", methods=["DELETE"])
def log_history_delete_api(filename):
    ok = delete_history_log(filename)
    if ok:
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": "Failed to delete"}), 500

@api_bp.route("/logs/current", methods=["DELETE"])
def log_current_delete_api():
    ok = clear_current_log_session()
    if ok:
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": "Failed to delete"}), 500

@api_bp.route("/accounts", methods=["GET"])
def list_accounts_api():
    accounts = parse_accounts()
    # Attach CPA sync status per account
    try:
        from src.services.cpa_sync import get_cpa_config, build_sync_status, fetch_remote_files
        base_url, token, proxy = get_cpa_config()
        if base_url and token:
            result = build_sync_status(base_url, token, proxy)
            status_map = {a["name"]: a["status"] for a in result.get("accounts", [])}
            label_map = {
                "synced": "已同步",
                "pending_upload": "待上传",
                "remote_only": "仅远程",
                "remote_deleted": "远程已删除",
            }
            try:
                remote_map = fetch_remote_files(base_url, token, proxy)
            except Exception:
                remote_map = {}
            for acc in accounts:
                email_key = acc.get("email", "")
                st = status_map.get(email_key) or status_map.get(email_key.lower())
                if st:
                    acc["cpa_status"] = label_map.get(st, st)
                rem = remote_map.get(email_key) or remote_map.get(email_key.lower())
                if rem is not None:
                    acc["remote_disabled"] = bool(rem.get("disabled"))
    except Exception:
        pass
    return jsonify(accounts)

@api_bp.route("/accounts", methods=["DELETE"])
def delete_accounts_api():
    body = request.get_json(force=True) or {}
    indices = set(body.get("indices", []))
    mode = body.get("mode", "selected")

    accounts = parse_accounts()
    if mode == "all":
        write_accounts([])
        for acc in accounts:
            delete_token_file(acc.get("email", ""))
        return jsonify({"ok": True, "deleted": len(accounts)})

    to_delete = [a for a in accounts if a["index"] in indices]
    for acc in to_delete:
        delete_token_file(acc.get("email", ""))

    remaining = [a for a in accounts if a["index"] not in indices]
    write_accounts([a for a in remaining if a.get("oauth_status") != "token-only"])
    return jsonify({"ok": True, "deleted": len(to_delete)})

@api_bp.route("/accounts/set-disabled", methods=["POST"])
def set_accounts_disabled_api():
    """批量启用/禁用账号（本地 + CPA 远程同步）。"""
    body = request.get_json(force=True) or {}
    indices = set(body.get("indices", []))
    disabled = bool(body.get("disabled", False))
    if not indices:
        return jsonify({"ok": False, "error": "未指定账号"}), 400

    from src.services.cpa_sync import get_cpa_config, set_remote_disabled
    try:
        base_url, token, proxy = get_cpa_config()
    except RuntimeError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    has_cpa = bool(base_url and token)

    accounts = parse_accounts()
    targets = [a for a in accounts if a["index"] in indices and a.get("email")]

    local_ok = 0
    local_fail = []
    remote_ok = 0
    remote_fail = []
    remote_skipped = 0

    for acc in targets:
        email = acc["email"]
        ok, err = set_local_disabled(email, disabled)
        if ok:
            local_ok += 1
        else:
            local_fail.append({"email": email, "error": err})
            continue
        if not has_cpa:
            remote_skipped += 1
            continue
        r_ok, r_err = set_remote_disabled(base_url, token, email, disabled, proxy)
        if r_ok:
            remote_ok += 1
        else:
            remote_fail.append({"email": email, "error": r_err})

    return jsonify({
        "ok": not local_fail and not remote_fail,
        "disabled": disabled,
        "local_ok": local_ok,
        "local_fail": local_fail,
        "remote_ok": remote_ok,
        "remote_fail": remote_fail,
        "remote_skipped": remote_skipped,
        "has_cpa": has_cpa,
    })


@api_bp.route("/export", methods=["POST"])
def export_oauth_api():
    body = request.get_json(force=True) or {}
    mode = body.get("mode", "all")
    indices = body.get("indices", [])
    
    buf, filename_or_err = export_tokens_zip(mode, indices)
    if buf is None:
        return jsonify({"error": filename_or_err}), 404
        
    from flask import send_file
    return send_file(
        buf,
        mimetype="application/zip",
        as_attachment=True,
        download_name=filename_or_err
    )

@api_bp.route("/pool-status", methods=["GET"])
def pool_status_api():
    import requests as std_requests
    import os
    from src.utils.account import TOKEN_DIR
    cfg = read_config()
    base_url = (cfg.get("SUB2API_URL") or "").strip().rstrip("/")
    token = (cfg.get("SUB2API_TOKEN") or "").strip()
    try:
        proxy = get_request_proxy(cfg, require_singbox=bool(cfg.get("cpa_use_proxy"))) if cfg.get("cpa_use_proxy") else None
    except RuntimeError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    if not base_url or not token:
        return jsonify({"ok": False, "error": "未配置 CPA"}), 400
    try:
        s = std_requests.Session()
        s.verify = False
        if proxy:
            s.proxies = build_requests_proxies(proxy)
        url = f"{base_url}/v0/management/auth-files"
        resp = s.get(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}, timeout=15)
        resp.raise_for_status()
        raw = resp.json()
        files = raw.get("files", []) if isinstance(raw, dict) else []
        remote = len(files)
        local = 0
        if os.path.isdir(TOKEN_DIR):
            local = len([f for f in os.listdir(TOKEN_DIR) if f.endswith(".json") and os.path.isfile(os.path.join(TOKEN_DIR, f))])
        return jsonify({"ok": True, "remote": remote, "local": local})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@api_bp.route("/sync-status", methods=["GET"])
def sync_status_api():
    try:
        base_url, token, proxy = get_cpa_config()
    except RuntimeError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    if not base_url or not token:
        return jsonify({"ok": False, "error": "请先配置 CPA 地址和 Token"}), 400
    try:
        result = build_sync_status(base_url, token, proxy)
        return jsonify({"ok": True, **result})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@api_bp.route("/bisync-cpa", methods=["POST"])
def bisync_cpa_api():
    ok, err = start_bisync_cpa_task()
    if ok:
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": err}), 409

@api_bp.route("/keepalive/start", methods=["POST"])
def keepalive_start_api():
    ok = start_keepalive()
    if ok:
        broadcast_log("[保活] ✅ 保活功能已启动")
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": "保活已在运行中"}), 409

@api_bp.route("/keepalive/stop", methods=["POST"])
def keepalive_stop_api():
    stop_keepalive()
    broadcast_log("[保活] ⏹ 保活功能已停止")
    return jsonify({"ok": True})

@api_bp.route("/keepalive/status", methods=["GET"])
def keepalive_status_api():
    return jsonify(get_keepalive_status())

@api_bp.route("/keepalive/history", methods=["GET"])
def keepalive_history_api():
    return jsonify({"ok": True, "items": read_keepalive_history()})

@api_bp.route("/keepalive/history", methods=["DELETE"])
def keepalive_history_delete_api():
    body = request.get_json(force=True) or {}
    indices = body.get("indices", [])
    mode = body.get("mode", "selected")
    deleted = delete_keepalive_history(mode, indices)
    return jsonify({"ok": True, "deleted": deleted})

@api_bp.route("/dashboard-summary", methods=["GET"])
def dashboard_summary_api():
    accounts = parse_accounts()
    token_stats = count_token_stats()
    ka_status = get_keepalive_status()
    task_status = get_task_status()
    
    oauth_ok = 0
    token_only = 0
    oauth_error = 0

    for account in accounts:
        status = (account.get("oauth_status") or "").strip()
        if status == "token-only":
            token_only += 1
        elif "ok" in status:
            oauth_ok += 1
        elif status:
            oauth_error += 1

    sync_data = {
        "configured": False,
        "local": 0, "remote": 0,
        "pending_upload": 0, "remote_only": 0, "remote_deleted": 0, "synced": 0,
        "error": None,
    }
    sync_data.update(get_dashboard_sync_data())

    return jsonify({
        "ok": True,
        "accounts": {
            "total": len(accounts),
            "oauth_ok": oauth_ok,
            "token_only": token_only,
            "oauth_error": oauth_error,
        },
        "tokens": token_stats,
        "keepalive": ka_status,
        "register": task_status,
        "sync": sync_data,
    })

@api_bp.route("/webhook/test", methods=["POST"])
def webhook_test_api():
    body = request.get_json(silent=True) or {}
    cfg = body.get("config") or read_config()
    force = bool(body.get("force"))
    try:
        from src.core.notifier import send_webhook
        result = send_webhook(
            "测试通知",
            "这是一条来自 Codex Register 的测试消息。\n如果您看到此消息，说明 Webhook 配置正确！",
            cfg,
            force=force,
        )
        if result["ok"]:
            return jsonify({"ok": True, "detail": result["detail"]})
        return jsonify({"ok": False, "error": result["detail"]}), 400
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

# ─── SingBox 代理 ───

@api_bp.route("/singbox/parse", methods=["POST"])
def singbox_parse_api():
    body = request.get_json(force=True) or {}
    url = (body.get("url") or "").strip()
    proxy = (body.get("proxy") or "").strip() or None
    if not url:
        return jsonify({"ok": False, "error": "缺少订阅地址"}), 400
    try:
        details = inspect_subscription(url, proxy=proxy)
        cached_payload = save_cached_subscription(url, details)
        names = [n["tag"] for n in details["nodes"]]
        return jsonify({
            "ok": True,
            "cached_at": cached_payload["cached_at"],
            "count": len(names),
            "content_type": details.get("content_type", ""),
            "nodes": names,
            "payload_type": details["payload_type"],
            "profile_name": details["profile_name"],
            "source_type": details["source_type"],
            "warnings": details["warnings"],
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@api_bp.route("/singbox/start", methods=["POST"])
def singbox_start_api():
    body = request.get_json(force=True) or {}
    url = (body.get("url") or "").strip()
    proxy = (body.get("proxy") or "").strip() or None
    listen_port = safe_int(body.get("listen_port"), 10810, minimum=1)
    api_port = safe_int(body.get("api_port"), 9090, minimum=1)
    if not url:
        return jsonify({"ok": False, "error": "缺少订阅地址"}), 400
    try:
        cached = load_cached_subscription(url)
        cache_hit = cached is not None
        if not cached:
            details = inspect_subscription(url, proxy=proxy)
            cached = save_cached_subscription(url, details)
        nodes = get_cached_node_pool(url)
        if not nodes:
            return jsonify({"ok": False, "error": "缓存中没有可用节点，请先重新解析或执行节点测试"}), 400
        start_singbox(nodes, listen_port=listen_port, api_port=api_port)
        return jsonify({
            "ok": True,
            "count": len(nodes),
            "cached": cache_hit,
            "pool_only": bool((cached.get("health_check") or {}).get("available_tags")),
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@api_bp.route("/singbox/stop", methods=["POST"])
def singbox_stop_api():
    stop_singbox()
    return jsonify({"ok": True})

@api_bp.route("/singbox/status", methods=["GET"])
def singbox_status_api():
    url = request.args.get("url", "").strip()
    nodes = []
    results = []
    if url:
        try:
            from src.services.singbox_cache import load_cached_subscription
            payload = load_cached_subscription(url)
            if payload:
                nodes = [item.get("tag") for item in payload.get("nodes", []) if isinstance(item, dict) and item.get("tag")]
                results = payload.get("health_check", {}).get("results", [])
        except Exception:
            pass
    return jsonify({
        "ok": True,
        **get_singbox_status(),
        "cached_nodes": nodes,
        "test_results": results
    })

@api_bp.route("/singbox/test", methods=["POST"])
def singbox_test_api():
    body = request.get_json(force=True) or {}
    url = (body.get("url") or "").strip()
    test_url = (body.get("test_url") or "").strip() or None
    if not url:
        return jsonify({"ok": False, "error": "缺少订阅地址"}), 400

    status = get_singbox_status()
    if not status.get("running"):
        return jsonify({"ok": False, "error": "SingBox 未运行，无法执行节点测试"}), 409

    cached = load_cached_subscription(url)
    if not cached:
        return jsonify({"ok": False, "error": "请先解析订阅并写入本地缓存"}), 400

    full_nodes = cached["nodes"]
    if not full_nodes:
        return jsonify({"ok": False, "error": "本地缓存中没有可测试节点"}), 400

    try:
        runtime_tags = get_runtime_node_names()
        full_tags = [node.get("tag") for node in full_nodes if node.get("tag")]
        if not _same_node_tags(runtime_tags, full_tags):
            start_singbox(full_nodes, listen_port=status["listen_port"], api_port=status["api_port"])
            runtime_tags = full_tags
        test_result = batch_test_nodes(full_nodes, test_url=test_url)
        cache_payload = update_cached_node_health(url, test_result["results"], test_result["test_url"])
        available_nodes = test_result["available_nodes"]
        available_tags = [node.get("tag") for node in available_nodes if node.get("tag")]
        if available_nodes:
            if not _same_node_tags(runtime_tags, available_tags):
                start_singbox(available_nodes, listen_port=status["listen_port"], api_port=status["api_port"])
        elif not _same_node_tags(runtime_tags, full_tags):
            start_singbox(full_nodes, listen_port=status["listen_port"], api_port=status["api_port"])

        return jsonify({
            "ok": True,
            "available": len(available_nodes),
            "best_node": test_result["best_node"],
            "results": test_result["results"],
            "test_url": test_result["test_url"],
            "tested_at": cache_payload["health_check"]["tested_at"],
            "total": len(full_nodes),
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


# ── HeroSMS ─────────────────────────────────────────────────

def _herosms_proxy():
    """读取 config 中的代理地址供 HeroSMS 请求使用"""
    cfg = read_config()
    return get_request_proxy(cfg, require_singbox=True)


def _build_sms_client(with_api_key=True):
    from src.core.herosms_client import HeroSMSClient, resolve_sms_provider_config

    cfg = read_config()
    provider = (request.args.get("provider") or cfg.get("sms_provider") or "herosms").strip().lower()
    provider_cfg = resolve_sms_provider_config(cfg, provider=provider)
    api_key = (request.args.get("api_key") or provider_cfg["api_key"] or "").strip()
    if with_api_key and not api_key:
        return None, jsonify({"error": f"{provider_cfg['label']} API Key not configured"}), 400
    try:
        proxy = _herosms_proxy()
    except RuntimeError as exc:
        return None, jsonify({"error": str(exc)}), 400
    client = HeroSMSClient(
        api_key,
        proxy=proxy,
        provider=provider_cfg["provider"],
        base_url=provider_cfg["base_url"],
    )
    return client, None, None


@api_bp.route("/sms/balance", methods=["GET"])
def sms_balance():
    client, error_response, status_code = _build_sms_client(with_api_key=True)
    if error_response is not None:
        return error_response, status_code
    try:
        balance = client.get_balance()
        return jsonify({"balance": balance})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@api_bp.route("/sms/services", methods=["GET"])
def sms_services():
    client, error_response, status_code = _build_sms_client(with_api_key=False)
    if error_response is not None:
        return error_response, status_code
    country = request.args.get("country")
    try:
        services = client.get_services(country=country, lang="cn")
        return jsonify({"services": services})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@api_bp.route("/sms/countries", methods=["GET"])
def sms_countries():
    client, error_response, status_code = _build_sms_client(with_api_key=False)
    if error_response is not None:
        return error_response, status_code
    try:
        countries = client.get_countries()
        return jsonify({"countries": countries})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@api_bp.route("/sms/prices", methods=["GET"])
def sms_prices():
    client, error_response, status_code = _build_sms_client(with_api_key=True)
    if error_response is not None:
        return error_response, status_code
    service = request.args.get("service")
    country = request.args.get("country")
    try:
        prices = client.get_prices(service=service, country=country)
        return jsonify({"prices": prices})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@api_bp.route("/herosms/balance", methods=["GET"])
def herosms_balance():
    return sms_balance()


@api_bp.route("/herosms/services", methods=["GET"])
def herosms_services():
    return sms_services()


@api_bp.route("/herosms/countries", methods=["GET"])
def herosms_countries():
    return sms_countries()


@api_bp.route("/herosms/prices", methods=["GET"])
def herosms_prices():
    return sms_prices()
