import os
import json
import time
import requests as std_requests
import concurrent.futures

from src.utils.config import read_config
from src.utils.account import is_codex_token, load_all_sync_states, TOKEN_DIR
from src.services.logger import broadcast_log
from src.services.proxy import build_requests_proxies, get_request_proxy

_dashboard_sync_cache = {
    "key": None,
    "expires_at": 0,
    "data": None,
}
DASHBOARD_SYNC_CACHE_TTL = 15

def get_cpa_config():
    cfg = read_config()
    proxy = get_request_proxy(cfg, require_singbox=True) if cfg.get("cpa_use_proxy") else ""
    return (
        (cfg.get("SUB2API_URL") or "").strip().rstrip("/"),
        (cfg.get("SUB2API_TOKEN") or "").strip(),
        proxy,
    )

def cpa_session(proxy=""):
    s = std_requests.Session()
    s.verify = False
    proxies = build_requests_proxies(proxy)
    if proxies:
        s.proxies = proxies
    return s

def fetch_remote_files(base_url, token, proxy=""):
    url = f"{base_url}/v0/management/auth-files"
    s = cpa_session(proxy)
    resp = s.get(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}, timeout=15)
    resp.raise_for_status()
    raw = resp.json()
    files = raw.get("files", []) if isinstance(raw, dict) else []
    result = {}
    for f in files:
        n = f.get("name", "")
        key = n[:-5] if n.endswith(".json") else n
        result[key] = f
    return result


def set_remote_disabled(base_url, token, email, disabled, proxy=""):
    """切换 CPA 远程账号启用/禁用状态。

    使用 CLIProxyAPI Management Center WebUI 实际调用的专用端点：
      PATCH /v0/management/auth-files/status
      body: {"name": "<email>.json", "disabled": true/false}

    返回 (ok, detail)。
    """
    if not email:
        return False, "empty email"
    try:
        s = cpa_session(proxy)
        url = f"{base_url}/v0/management/auth-files/status"
        r = s.patch(
            url,
            json={"name": f"{email}.json", "disabled": bool(disabled)},
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            timeout=15,
        )
        if r.status_code in (200, 204):
            return True, None
        return False, f"HTTP {r.status_code}: {r.text[:200]}"
    except Exception as e:
        return False, str(e)

def _read_local_disabled(name):
    fpath = os.path.join(TOKEN_DIR, f"{name}.json")
    try:
        with open(fpath, "r", encoding="utf-8") as f:
            return bool(json.load(f).get("disabled"))
    except Exception:
        return False


def build_sync_status(base_url, token, proxy=""):
    local_names = set()
    if os.path.isdir(TOKEN_DIR):
        for f in os.listdir(TOKEN_DIR):
            if f.endswith(".json"):
                fpath = os.path.join(TOKEN_DIR, f)
                if os.path.isfile(fpath) and is_codex_token(fpath):
                    local_names.add(f[:-5])

    remote_map = fetch_remote_files(base_url, token, proxy)
    remote_names = set(remote_map.keys())
    sync_states = load_all_sync_states()
    all_names = local_names | remote_names

    accounts = []
    summary = {
        "synced": 0, "pending_upload": 0, "remote_only": 0,
        "remote_deleted": 0, "disabled_mismatch": 0,
    }
    for name in sorted(all_names):
        in_local = name in local_names
        in_remote = name in remote_names
        state = sync_states.get(name) or {}
        last_synced = state.get("last_synced_at")
        local_disabled = _read_local_disabled(name) if in_local else None
        remote_disabled = bool(remote_map[name].get("disabled")) if in_remote else None

        if in_local and in_remote:
            status, location = "synced", "both"
        elif in_local and not in_remote:
            # 有过同步履历 → 远程被删除；否则视为本地新建待上传
            if last_synced:
                status, location = "remote_deleted", "local"
            else:
                status, location = "pending_upload", "local"
        else:
            status, location = "remote_only", "remote"
        summary[status] = summary.get(status, 0) + 1
        if status == "synced" and local_disabled is not None and remote_disabled is not None \
                and local_disabled != remote_disabled:
            summary["disabled_mismatch"] += 1
        accounts.append({
            "name": name,
            "status": status,
            "location": location,
            "local_disabled": local_disabled,
            "remote_disabled": remote_disabled,
        })

    order = {"pending_upload": 0, "remote_only": 1, "remote_deleted": 2, "synced": 3}
    accounts.sort(key=lambda x: order.get(x["status"], 99))
    return {"accounts": accounts, "summary": summary, "local": len(local_names), "remote": len(remote_names)}

def get_dashboard_sync_data():
    try:
        base_url, token, proxy = get_cpa_config()
    except RuntimeError as exc:
        return {
            "configured": True,
            "local": 0, "remote": 0,
            "pending_upload": 0, "remote_only": 0, "remote_deleted": 0, "synced": 0,
            "error": str(exc),
        }
    if not base_url or not token:
        return {
            "configured": False,
            "local": 0, "remote": 0,
            "pending_upload": 0, "remote_only": 0, "remote_deleted": 0, "synced": 0,
            "error": None,
        }

    cache_key = (base_url, token, proxy)
    now = time.time()
    if _dashboard_sync_cache["key"] == cache_key and _dashboard_sync_cache["expires_at"] > now:
        return dict(_dashboard_sync_cache["data"])

    sync_data = {
        "configured": True,
        "local": 0, "remote": 0,
        "pending_upload": 0, "remote_only": 0, "remote_deleted": 0, "synced": 0,
        "error": None,
    }
    try:
        result = build_sync_status(base_url, token, proxy)
        summary = result.get("summary", {})
        sync_data.update({
            "local": result.get("local", 0),
            "remote": result.get("remote", 0),
            "pending_upload": summary.get("pending_upload", 0),
            "remote_only": summary.get("remote_only", 0),
            "remote_deleted": summary.get("remote_deleted", 0),
            "synced": summary.get("synced", 0),
        })
    except Exception as exc:
        sync_data["error"] = str(exc)

    _dashboard_sync_cache.update({
        "key": cache_key,
        "expires_at": now + DASHBOARD_SYNC_CACHE_TTL,
        "data": dict(sync_data),
    })
    return sync_data
