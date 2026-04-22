import os
import io
import json
import time
import zipfile
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_DIR = os.path.join(BASE_DIR, "data")
ACCOUNTS_FILE = os.path.join(DATA_DIR, "registered_accounts.txt")
TOKEN_DIR = os.path.join(DATA_DIR, "codex_tokens")
SYNC_STATE_DIR = os.path.join(DATA_DIR, "sync_state")
SYNC_STATE_MIGRATED_FLAG = os.path.join(SYNC_STATE_DIR, ".migrated")


def _normalize_email_key(value):
    return str(value or "").strip().casefold()


def _sync_state_path(email):
    return os.path.join(SYNC_STATE_DIR, f"{email}.json")


def read_sync_state(email):
    if not email:
        return None
    path = _sync_state_path(email)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _write_sync_state_raw(email, data):
    if not email:
        return
    os.makedirs(SYNC_STATE_DIR, exist_ok=True)
    path = _sync_state_path(email)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def mark_local_new(email):
    """注册任务刚生成 token，尚未上传。"""
    _write_sync_state_raw(email, {"email": email, "origin": "local", "last_synced_at": None})


def mark_synced(email, origin=None):
    """上传成功 / 拉取到本地 / 首次迁移 → 视为已同步。"""
    existing = read_sync_state(email) or {}
    resolved_origin = origin or existing.get("origin") or "local"
    _write_sync_state_raw(email, {
        "email": email,
        "origin": resolved_origin,
        "last_synced_at": time.time(),
    })


def mark_from_remote(email):
    """从 CPA 拉取下来的文件。"""
    mark_synced(email, origin="remote")


def delete_sync_state(email):
    if not email:
        return
    path = _sync_state_path(email)
    try:
        if os.path.isfile(path):
            os.remove(path)
    except Exception:
        pass


def load_all_sync_states():
    result = {}
    if not os.path.isdir(SYNC_STATE_DIR):
        return result
    for fname in os.listdir(SYNC_STATE_DIR):
        if not fname.endswith(".json") or fname.startswith("."):
            continue
        email = fname[:-5]
        data = read_sync_state(email)
        if data:
            result[email] = data
    return result


def ensure_sync_state_initialized():
    """首次启动：把当前所有本地 token 视为已同步（用户已手动对齐）。"""
    if os.path.isfile(SYNC_STATE_MIGRATED_FLAG):
        return
    os.makedirs(SYNC_STATE_DIR, exist_ok=True)
    if os.path.isdir(TOKEN_DIR):
        for fname in os.listdir(TOKEN_DIR):
            if not fname.endswith(".json"):
                continue
            fpath = os.path.join(TOKEN_DIR, fname)
            if not os.path.isfile(fpath) or not is_codex_token(fpath):
                continue
            email = fname[:-5]
            if read_sync_state(email) is None:
                mark_synced(email, origin="local")
    with open(SYNC_STATE_MIGRATED_FLAG, "w", encoding="utf-8") as f:
        f.write(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


def _format_registered_at(filepath):
    try:
        timestamp = os.path.getctime(filepath)
    except OSError:
        return ""
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")


def _read_token_json(fpath):
    try:
        with open(fpath, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _list_token_entries():
    entries = []
    if not os.path.isdir(TOKEN_DIR):
        return entries
    for fname in sorted(os.listdir(TOKEN_DIR)):
        fpath = os.path.join(TOKEN_DIR, fname)
        if not fname.endswith(".json") or not os.path.isfile(fpath):
            continue
        data = _read_token_json(fpath)
        entries.append({
            "display_name": fname[:-5],
            "email_key": _normalize_email_key(fname[:-5]),
            "registered_at": _format_registered_at(fpath),
            "disabled": bool(data.get("disabled")),
            "disabled_reason": data.get("disabled_reason") or "",
        })
    return entries


def _build_token_entry_map(token_entries):
    return {
        entry["email_key"]: entry
        for entry in token_entries
        if entry.get("email_key")
    }


def _lookup_token_entry(email, token_entry_map):
    email_key = _normalize_email_key(email)
    if not email_key:
        return None
    return token_entry_map.get(email_key)


def _lookup_registered_at(email, token_entry_map):
    entry = _lookup_token_entry(email, token_entry_map)
    return entry["registered_at"] if entry else ""

def is_codex_token(filepath):
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get("type") == "codex"
    except Exception:
        return False

def parse_accounts():
    accounts = []
    seen_email_keys = set()
    token_entries = _list_token_entries()
    token_entry_map = _build_token_entry_map(token_entries)

    if os.path.exists(ACCOUNTS_FILE):
        with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
            for i, line in enumerate(f):
                line = line.strip()
                if not line:
                    continue
                parts = line.split("----")
                email = parts[0] if len(parts) > 0 else ""
                entry = _lookup_token_entry(email, token_entry_map)
                acc = {
                    "index": i,
                    "email": email,
                    "password": parts[1] if len(parts) > 1 else "",
                    "email_password": parts[2] if len(parts) > 2 else "",
                    "oauth_status": parts[3] if len(parts) > 3 else "",
                    "mail_token": parts[4] if len(parts) > 4 else "",
                    "registered_at": entry["registered_at"] if entry else "",
                    "disabled": bool(entry["disabled"]) if entry else False,
                    "disabled_reason": entry["disabled_reason"] if entry else "",
                    "raw": line,
                }
                accounts.append(acc)
                if email:
                    seen_email_keys.add(_normalize_email_key(email))

    if os.path.isdir(TOKEN_DIR):
        for entry in token_entries:
            if entry["email_key"] in seen_email_keys:
                continue
            idx = len(accounts)
            accounts.append({
                "index": idx,
                "email": entry["display_name"],
                "password": "",
                "email_password": "",
                "oauth_status": "token-only",
                "registered_at": entry["registered_at"],
                "disabled": bool(entry["disabled"]),
                "disabled_reason": entry["disabled_reason"],
                "raw": entry["display_name"],
            })
    return accounts

def write_accounts(accounts):
    with open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
        for acc in accounts:
            f.write(acc["raw"] + "\n")

def delete_token_file(email):
    if not email:
        return
    fname = f"{email}.json"
    fpath = os.path.join(TOKEN_DIR, fname)
    try:
        if os.path.isfile(fpath):
            os.remove(fpath)
    except Exception:
        pass
    delete_sync_state(email)

def set_local_disabled(email, disabled, reason="manual"):
    """更新本地 token JSON 的 disabled 字段。返回 (ok, error)。"""
    if not email:
        return False, "empty email"
    fpath = os.path.join(TOKEN_DIR, f"{email}.json")
    if not os.path.isfile(fpath):
        return False, "token not found"
    try:
        with open(fpath, "r", encoding="utf-8") as f:
            data = json.load(f)
        if disabled:
            data["disabled"] = True
            data["disabled_reason"] = reason or "manual"
        else:
            data.pop("disabled", None)
            data.pop("disabled_reason", None)
        with open(fpath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return True, None
    except Exception as e:
        return False, str(e)


def iter_codex_token_files():
    if not os.path.isdir(TOKEN_DIR):
        return []
    files = []
    for fname in sorted(os.listdir(TOKEN_DIR)):
        if not fname.endswith(".json"):
            continue
        fpath = os.path.join(TOKEN_DIR, fname)
        if os.path.isfile(fpath) and is_codex_token(fpath):
            files.append(fpath)
    return files

def count_token_stats():
    stats = {"total": 0, "active": 0, "disabled": 0}
    for fpath in iter_codex_token_files():
        stats["total"] += 1
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                data = json.load(f)
            if data.get("disabled"):
                stats["disabled"] += 1
            else:
                stats["active"] += 1
        except Exception:
            stats["active"] += 1
    return stats

def export_tokens_zip(mode, indices):
    if mode == "selected":
        accounts = parse_accounts()
        target_emails = {
            _normalize_email_key(a["email"])
            for a in accounts
            if a["index"] in set(indices)
        }
    else:
        target_emails = None
        
    if not os.path.isdir(TOKEN_DIR):
        return None, "codex_tokens 目录不存在"

    buf = io.BytesIO()
    exported = 0

    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for fname in sorted(os.listdir(TOKEN_DIR)):
            if not fname.endswith(".json"):
                continue
            fpath = os.path.join(TOKEN_DIR, fname)
            try:
                with open(fpath, "r", encoding="utf-8") as tf:
                    content = tf.read()
            except Exception:
                continue

            if target_emails is not None:
                stem = _normalize_email_key(fname[:-5])
                if stem not in target_emails:
                    continue

            zf.writestr(fname, content)
            exported += 1

    if exported == 0:
        return None, "没有找到匹配的 Token 文件"
    
    buf.seek(0)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return buf, f"codex_tokens_{ts}.zip"
