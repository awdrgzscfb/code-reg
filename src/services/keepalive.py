import os
import sys
import json
import threading
import concurrent.futures
from datetime import datetime, timedelta, timezone

from src.utils.config import read_config, safe_int, read_json_file, write_json_file, BASE_DIR
from src.utils.account import count_token_stats, iter_codex_token_files, ACCOUNTS_FILE, TOKEN_DIR, mark_from_remote
from src.services.logger import broadcast_log, start_log_session, complete_log_session
from src.services.cpa_sync import build_sync_status, cpa_session
from src.services.proxy import SINGBOX_TASK_PROXY, get_request_proxy, get_task_proxy

KEEPALIVE_HISTORY_PATH = os.path.join(BASE_DIR, "data", "keepalive_history.json")
KEEPALIVE_HISTORY_LIMIT = 50
DEFAULT_KEEPALIVE_MAX_PROBE = 150
DEFAULT_KEEPALIVE_PROBE_WORKERS = 5
DEFAULT_KEEPALIVE_REGISTER_WORKERS = 3
UTC_PLUS_8 = timezone(timedelta(hours=8))

_keepalive_lock = threading.Lock()
_keepalive_running = False
_keepalive_stop_event = threading.Event()
_keepalive_status = {
    "last_run": None,
    "next_run": None,
    "last_result": None,
}


def _log_singbox_runtime(context, proxy):
    if proxy != "singbox://":
        return
    try:
        from src.services.singbox import format_runtime_node_log
        broadcast_log(format_runtime_node_log(context))
    except Exception as exc:
        broadcast_log(f"[SingBox] {context}: 节点状态读取失败 - {exc}")


def _reload_config_loader():
    """重新加载 config_loader 模块以获取最新配置。
    抑制模块顶层的启动警告 print，避免保活日志噪音。
    """
    import importlib, io
    from src.core import config_loader as config_loader_module
    old_stdout = sys.stdout
    sys.stdout = io.StringIO()
    try:
        return importlib.reload(config_loader_module)
    finally:
        sys.stdout = old_stdout

def read_keepalive_history():
    data = read_json_file(KEEPALIVE_HISTORY_PATH, [])
    return data if isinstance(data, list) else []

def append_keepalive_history(entry):
    history = read_keepalive_history()
    history.insert(0, entry)
    write_json_file(KEEPALIVE_HISTORY_PATH, history[:KEEPALIVE_HISTORY_LIMIT])

def delete_keepalive_history(mode, indices):
    history = read_keepalive_history()
    if mode == "all":
        write_json_file(KEEPALIVE_HISTORY_PATH, [])
        return len(history)
    
    indices_set = set(indices)
    new_history = []
    deleted = 0
    # since we render using loop index, we match exactly the index
    for i, item in enumerate(history):
        if i in indices_set:
            deleted += 1
        else:
            new_history.append(item)
    write_json_file(KEEPALIVE_HISTORY_PATH, new_history)
    return deleted

def get_keepalive_status():
    history = read_keepalive_history()
    latest_history = history[0] if history else None
    return {
        "running": _keepalive_running,
        "last_run": _keepalive_status.get("last_run") or (latest_history or {}).get("timestamp"),
        "next_run": _keepalive_status.get("next_run"),
        "last_result": _keepalive_status.get("last_result") or latest_history,
    }

def _keepalive_loop():
    global _keepalive_running
    import multiprocessing
    from src.services.task import _task_subprocess

    while not _keepalive_stop_event.is_set():
        # 为当前保活周期创建一个历史日志文件
        ts_now = datetime.now().strftime("%Y%m%d_%H%M%S")
        start_log_session(f"keepalive_{ts_now}")

        cfg = read_config()
        interval = safe_int(cfg.get("keepalive_interval", 3600), 3600, 300)
        target = safe_int(cfg.get("keepalive_target_count", 20), 20, 0)
        base_url = (cfg.get("SUB2API_URL") or "").strip().rstrip("/")
        token = (cfg.get("SUB2API_TOKEN") or "").strip()
        try:
            task_proxy = get_task_proxy(cfg)
            if task_proxy == SINGBOX_TASK_PROXY:
                get_request_proxy(cfg, require_singbox=True)
            cpa_proxy = get_request_proxy(cfg, require_singbox=True) if cfg.get("cpa_use_proxy") else ""
        except RuntimeError as exc:
            broadcast_log(f"[保活] ❌ 代理初始化失败: {exc}")
            complete_log_session()
            _keepalive_stop_event.set()
            with _keepalive_lock:
                _keepalive_running = False
            return
        has_cpa = bool(base_url and token)

        probe_enabled = cfg.get("keepalive_probe_usage", False)
        quota_action = cfg.get("keepalive_quota_action", "disable")
        delete_401 = cfg.get("keepalive_delete_401", True)
        auto_reenable = cfg.get("keepalive_auto_reenable", True)
        max_probe = safe_int(cfg.get("keepalive_max_probe", DEFAULT_KEEPALIVE_MAX_PROBE),
                               DEFAULT_KEEPALIVE_MAX_PROBE, 0)
        probe_workers = safe_int(cfg.get("keepalive_probe_workers", DEFAULT_KEEPALIVE_PROBE_WORKERS),
                                   DEFAULT_KEEPALIVE_PROBE_WORKERS, 1)
        register_workers = safe_int(cfg.get("keepalive_register_workers", DEFAULT_KEEPALIVE_REGISTER_WORKERS),
                                     DEFAULT_KEEPALIVE_REGISTER_WORKERS, 1)
        now = datetime.now(UTC_PLUS_8)
        _keepalive_status["last_run"] = now.strftime("%Y-%m-%d %H:%M:%S")
        _keepalive_status["next_run"] = (now + timedelta(seconds=interval)).strftime("%Y-%m-%d %H:%M:%S")

        broadcast_log(f"[保活] ═══ 保活周期开始 ═══")
        broadcast_log(f"[保活] 目标: {target} | 间隔: {interval}s | CPA: {'已配置' if has_cpa else '未配置'} | Usage探测: {'开' if probe_enabled else '关'}")

        if has_cpa:
            try:
                broadcast_log("[保活] 步骤1: 从 CPA 同步远程账号...")
                sync_info = build_sync_status(base_url, token, cpa_proxy)
                to_download = [a["name"] for a in sync_info["accounts"] if a["status"] == "remote_only"]
                if to_download:
                    os.makedirs(TOKEN_DIR, exist_ok=True)
                    downloaded = 0
                    s = cpa_session(cpa_proxy)
                    api_url = f"{base_url}/v0/management/auth-files"
                    for name in to_download:
                        fname = f"{name}.json"
                        try:
                            r = s.get(f"{api_url}/download",
                                      params={"name": fname},
                                      headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                                      timeout=15)
                            r.raise_for_status()
                            acc_data = r.json()
                            if acc_data.get("type") != "codex":
                                continue
                            dst = os.path.join(TOKEN_DIR, fname)
                            with open(dst, "w", encoding="utf-8") as f:
                                json.dump(acc_data, f, ensure_ascii=False, indent=2)
                            mark_from_remote(name)
                            downloaded += 1
                        except Exception:
                            pass
                    broadcast_log(f"[保活] 从 CPA 下载了 {downloaded} 个新账号")
                else:
                    broadcast_log(f"[保活] CPA 远程 {sync_info['remote']} 个账号已全部同步到本地，无需下载")
            except Exception as e:
                broadcast_log(f"[保活] ⚠️ CPA 同步失败，跳过: {e}")

        try:
            config_loader = _reload_config_loader()
        except Exception as exc:
            broadcast_log(f"[保活] ❌ 刷新运行配置失败: {exc}")
            complete_log_session()
            _keepalive_stop_event.set()
            with _keepalive_lock:
                _keepalive_running = False
            return

        refresh_one_token = config_loader.refresh_one_token
        probe_usage = config_loader.probe_usage

        broadcast_log("[保活] 步骤2: 检测账号存活状态（阶段一: Token 刷新）...")
        local_tokens = iter_codex_token_files()

        alive_list = []
        dead_401 = []
        quota_limited = []
        error_list = []
        disabled_list = []
        active_tokens = []
        skipped_tokens = []

        if local_tokens:
            for fpath in local_tokens:
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if data.get("disabled"):
                        email = os.path.basename(fpath)[:-5]
                        disabled_list.append((fpath, email, data))
                    else:
                        active_tokens.append(fpath)
                except Exception:
                    active_tokens.append(fpath)

            if max_probe and len(active_tokens) > max_probe:
                skipped_tokens = active_tokens[max_probe:]
                active_tokens = active_tokens[:max_probe]
                broadcast_log(f"[保活] 启用最大探测限制: 本轮检测 {len(active_tokens)} 个活跃账号，跳过 {len(skipped_tokens)} 个")

            refresh_passed = []
            network_error_list = []

            def _refresh_one(fpath):
                result = refresh_one_token(fpath)
                email = os.path.basename(fpath)[:-5]
                if isinstance(result, dict):
                    return (fpath, email, "alive")
                if result == config_loader.TOKEN_REFRESH_AUTH_ERROR:
                    return (fpath, email, "401")
                if result in (
                    config_loader.TOKEN_REFRESH_NETWORK_ERROR,
                    config_loader.TOKEN_REFRESH_LOCAL_ERROR,
                ):
                    return (fpath, email, "network_error")
                return (fpath, email, "network_error")

            with concurrent.futures.ThreadPoolExecutor(max_workers=probe_workers) as ex:
                futures = {ex.submit(_refresh_one, fp): fp for fp in active_tokens}
                for future in concurrent.futures.as_completed(futures):
                    try:
                        fpath, email, status = future.result()
                        if status == "alive":
                            refresh_passed.append((fpath, email))
                        elif status == "network_error":
                            network_error_list.append((fpath, email))
                        else:
                            dead_401.append((fpath, email))
                    except Exception:
                        fp = futures[future]
                        network_error_list.append((fp, os.path.basename(fp)[:-5]))

            broadcast_log(f"[保活] Token 刷新: 通过 {len(refresh_passed)} | 401 {len(dead_401)} | 网络异常 {len(network_error_list)} | 已禁用 {len(disabled_list)}")

            # ═══ 网络故障安全保护 ═══
            # 当存活数为 0 且存在网络错误时，判定为基础设施故障（代理挂了 / SingBox 节点全挂 / 邮箱服务不可用等）
            # 立即停止保活循环，避免误删所有 token
            if len(refresh_passed) == 0 and len(network_error_list) > 0:
                broadcast_log(f"[保活] ❌ 安全保护触发: 所有 Token 刷新均网络异常 ({len(network_error_list)} 个)，"
                               f"疑似代理或网络故障，自动停止保活循环以防止误删！")
                broadcast_log(f"[保活] ⚠️ 请检查代理设置、SingBox 节点状态或网络连接后重新启动保活。")
                try:
                    from src.core.notifier import send_webhook, should_notify
                    cfg_for_notify = read_config()
                    send_webhook("保活紧急停止", f"⚠️ 保活安全保护触发:\n"
                                 f"所有 {len(network_error_list)} 个 Token 刷新均为网络异常，零存活。\n"
                                 f"已自动停止保活循环以防止误删全部账号。\n"
                                 f"请检查代理/网络后手动重启保活。", cfg_for_notify, force=True)
                except Exception:
                    pass
                complete_log_session()
                _keepalive_stop_event.set()
                with _keepalive_lock:
                    _keepalive_running = False
                return

            if probe_enabled and refresh_passed:
                if has_cpa:
                    broadcast_log(f"[保活] 回传 {len(refresh_passed)} 个 token 到 CPA...")
                    import urllib.parse as _urlparse
                    upload_ok = 0
                    upload_fail = 0

                    def _upload_one(fpath_email):
                        fpath, email = fpath_email
                        try:
                            with open(fpath, "r", encoding="utf-8") as f:
                                content = f.read()
                            filename = os.path.basename(fpath)
                            encoded = _urlparse.quote(filename, safe="")
                            s = cpa_session(cpa_proxy)
                            r = s.post(
                                f"{base_url}/v0/management/auth-files?name={encoded}",
                                data=content,
                                headers={
                                    "Authorization": f"Bearer {token}",
                                    "Content-Type": "application/json",
                                },
                                timeout=15,
                            )
                            return r.status_code == 200
                        except Exception:
                            return False

                    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
                        futures = {ex.submit(_upload_one, pe): pe for pe in refresh_passed}
                        for future in concurrent.futures.as_completed(futures):
                            try:
                                if future.result():
                                    upload_ok += 1
                                else:
                                    upload_fail += 1
                            except Exception:
                                upload_fail += 1
                    if upload_fail:
                        broadcast_log(f"[保活] Token 回传: 成功 {upload_ok} | 失败 {upload_fail}")

                cpa_metadata = {}
                if has_cpa:
                    try:
                        s = cpa_session(cpa_proxy)
                        r = s.get(f"{base_url}/v0/management/auth-files",
                                  headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                                  timeout=15)
                        r.raise_for_status()
                        cpa_files = r.json().get("files", []) if isinstance(r.json(), dict) else []
                        for item in cpa_files:
                            name = str(item.get("name") or "").strip()
                            if not name:
                                continue
                            ai = str(item.get("auth_index") or "").strip()
                            cid = ""
                            id_token_raw = item.get("id_token")
                            id_token_obj = None
                            if isinstance(id_token_raw, dict):
                                id_token_obj = id_token_raw
                            elif isinstance(id_token_raw, str) and id_token_raw.strip():
                                try:
                                    id_token_obj = json.loads(id_token_raw)
                                except Exception:
                                    pass
                            if isinstance(id_token_obj, dict):
                                for key in ("chatgpt_account_id", "chatgptAccountId", "account_id"):
                                    v = id_token_obj.get(key)
                                    if isinstance(v, str) and v.strip():
                                        cid = v.strip()
                                        break
                            email_key = name[:-5] if name.endswith(".json") else name
                            cpa_metadata[email_key] = {"auth_index": ai, "chatgpt_account_id": cid}
                        pass
                    except Exception as e:
                        broadcast_log(f"[保活] ⚠️ 获取 CPA 元数据失败: {e}")

                def _probe_one(fpath_email):
                    fpath, email = fpath_email
                    meta = cpa_metadata.get(email, {})
                    ai = meta.get("auth_index", "")
                    cid = meta.get("chatgpt_account_id", "")
                    if not cid:
                        try:
                            with open(fpath, "r", encoding="utf-8") as f:
                                d = json.load(f)
                            id_token = d.get("id_token")
                            if isinstance(id_token, dict):
                                for k in ("chatgpt_account_id", "chatgptAccountId", "account_id"):
                                    v = id_token.get(k)
                                    if isinstance(v, str) and v.strip():
                                        cid = v.strip()
                                        break
                        except Exception:
                            pass
                    status = probe_usage(fpath, base_url, token, cpa_proxy,
                                         auth_index=ai, chatgpt_account_id=cid)
                    return (fpath, email, status)

                probe_401_count = 0
                with concurrent.futures.ThreadPoolExecutor(max_workers=probe_workers) as ex:
                    futures = {ex.submit(_probe_one, pe): pe for pe in refresh_passed}
                    for future in concurrent.futures.as_completed(futures):
                        try:
                            fpath, email, status = future.result()
                            if status == "quota_limited":
                                quota_limited.append((fpath, email))
                            elif status == "401":
                                dead_401.append((fpath, email))
                                probe_401_count += 1
                            else:
                                alive_list.append(email)
                        except Exception:
                            fp = futures[future]
                            fpath, email = fp
                            alive_list.append(email)

                broadcast_log(f"[保活] Usage 探测: 存活 {len(alive_list)} | 401 {probe_401_count} | 限额 {len(quota_limited)}")
            else:
                alive_list = [email for _, email in refresh_passed]

        broadcast_log(f"[保活] 检测完成: 存活 {len(alive_list)} | 401 {len(dead_401)} | 限额 {len(quota_limited)} | 已禁用 {len(disabled_list)}")

        reenable_count = 0
        disabled_checked = 0
        if auto_reenable and disabled_list and probe_enabled:
            broadcast_log(f"[保活] 步骤3a: 检测 {len(disabled_list)} 个已禁用账号是否恢复...")

            def _probe_disabled(item):
                fpath, email, data = item
                status = probe_usage(fpath, base_url, token, cpa_proxy)
                return (fpath, email, data, status)

            with concurrent.futures.ThreadPoolExecutor(max_workers=probe_workers) as ex:
                futures = list(ex.map(_probe_disabled, disabled_list))
                disabled_checked = len(futures)
                for fpath, email, data, status in futures:
                    if status == "alive":
                        data.pop("disabled", None)
                        data.pop("disabled_reason", None)
                        try:
                            with open(fpath, "w", encoding="utf-8") as f:
                                json.dump(data, f, ensure_ascii=False, indent=2)
                            alive_list.append(email)
                            reenable_count += 1
                            broadcast_log(f"[保活]   🔄 已恢复: {email}")
                        except Exception:
                            pass
                        if has_cpa:
                            from src.services.cpa_sync import set_remote_disabled
                            ok, err = set_remote_disabled(base_url, token, email, False, cpa_proxy)
                            if ok:
                                broadcast_log(f"[保活]   ▶️ 远程已启用: {email}")
                            else:
                                broadcast_log(f"[保活]   ⚠️ 远程启用失败: {email} - {err}")

            if reenable_count:
                broadcast_log(f"[保活] 已恢复 {reenable_count} 个账号")

        if dead_401 and delete_401:
            broadcast_log(f"[保活] 步骤3b: 清理 {len(dead_401)} 个 401 账号...")
            for fpath, email in dead_401:
                try:
                    os.remove(fpath)
                    broadcast_log(f"[保活]   🗑 删除本地: {email}")
                except Exception:
                    pass
                if has_cpa:
                    try:
                        s = cpa_session(cpa_proxy)
                        fname = f"{email}.json"
                        del_url = f"{base_url}/v0/management/auth-files"
                        r = s.delete(del_url,
                                     params={"name": fname},
                                     headers={"Authorization": f"Bearer {token}"},
                                     timeout=15)
                        if r.status_code in (200, 204, 404):
                            broadcast_log(f"[保活]   🗑 删除远程: {email}")
                        else:
                            broadcast_log(f"[保活]   ⚠️ 远程删除失败: {email} ({r.status_code})")
                    except Exception as e:
                        broadcast_log(f"[保活]   ⚠️ 远程删除异常: {email} - {e}")

            dead_emails = {email for _, email in dead_401}
            if os.path.exists(ACCOUNTS_FILE):
                try:
                    with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
                        lines = f.readlines()
                    remaining = [l for l in lines if l.strip() and l.strip().split("----")[0] not in dead_emails]
                    with open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
                        f.writelines(remaining)
                except Exception:
                    pass
        elif dead_401:
            broadcast_log(f"[保活] 步骤3b: 发现 {len(dead_401)} 个 401 账号（配置为不删除）")

        if quota_limited:
            if quota_action == "disable":
                broadcast_log(f"[保活] 步骤3c: 禁用 {len(quota_limited)} 个限额账号...")
                for fpath, email in quota_limited:
                    try:
                        with open(fpath, "r", encoding="utf-8") as f:
                            data = json.load(f)
                        data["disabled"] = True
                        data["disabled_reason"] = "quota_limited"
                        with open(fpath, "w", encoding="utf-8") as f:
                            json.dump(data, f, ensure_ascii=False, indent=2)
                        broadcast_log(f"[保活]   ⏸️ 已禁用: {email}")
                    except Exception:
                        pass
                    if has_cpa:
                        from src.services.cpa_sync import set_remote_disabled
                        ok, err = set_remote_disabled(base_url, token, email, True, cpa_proxy)
                        if ok:
                            broadcast_log(f"[保活]   ⏸️ 远程已禁用: {email}")
                        else:
                            broadcast_log(f"[保活]   ⚠️ 远程禁用失败: {email} - {err}")
            elif quota_action == "delete":
                broadcast_log(f"[保活] 步骤3c: 删除 {len(quota_limited)} 个限额账号...")
                for fpath, email in quota_limited:
                    try:
                        os.remove(fpath)
                        broadcast_log(f"[保活]   🗑 删除: {email}")
                    except Exception:
                        pass
                    if has_cpa:
                        try:
                            s = cpa_session(cpa_proxy)
                            r = s.delete(f"{base_url}/v0/management/auth-files",
                                         params={"name": f"{email}.json"},
                                         headers={"Authorization": f"Bearer {token}"},
                                         timeout=15)
                        except Exception:
                            pass
        else:
            broadcast_log("[保活] 步骤3c: 无限额账号需处理")

        current_valid = count_token_stats()["active"]
        gap = max(0, target - current_valid)
        registered = 0

        if gap > 0 and target > 0:
            broadcast_log(f"[保活] 步骤4: 需补充 {gap} 个账号 (有效 {current_valid} / 目标 {target})")
            try:
                import multiprocessing
                reg_log_q = multiprocessing.Queue(maxsize=1000)
                proxy = task_proxy
                worker_count = min(gap, register_workers)
                _log_singbox_runtime("401补号启动前", proxy)
                if proxy == SINGBOX_TASK_PROXY:
                    get_request_proxy(cfg, require_singbox=True)
                    try:
                        from src.services.singbox import get_status
                        sb = get_status()
                        if sb.get("running"):
                            current = sb.get("current_node") or "-"
                            broadcast_log(f"[SingBox] 开始补号: {current} | 节点池 {sb.get('node_count', 0)}")
                    except Exception:
                        pass

                reg_process = multiprocessing.Process(
                    target=_task_subprocess,
                    args=(reg_log_q, gap, worker_count, proxy),
                    daemon=True,
                )
                reg_process.start()

                while reg_process.is_alive() or not reg_log_q.empty():
                    if _keepalive_stop_event.is_set():
                        reg_process.kill()
                        reg_process.join(timeout=2)
                        broadcast_log("[保活] ⚠️ 保活已停止，注册补充中断")
                        break
                    try:
                        import queue
                        msg = reg_log_q.get(timeout=1)
                        if isinstance(msg, dict) and msg.get("type") == "progress":
                            continue
                        broadcast_log(f"[保活] {msg}")
                    except queue.Empty:
                        pass
                    except Exception:
                        pass

                reg_process.join(timeout=5)
                new_count = count_token_stats()["total"]
                registered = max(0, new_count - len(local_tokens) + len(dead_401))
                broadcast_log(f"[保活] 注册补充完成，新增 {registered} 个账号")

            except Exception as e:
                broadcast_log(f"[保活] ❌ 注册补充异常: {e}")
        elif target > 0:
            broadcast_log(f"[保活] 步骤4: 账号充足，无需补充 (有效 {current_valid} / 目标 {target})")
        else:
            broadcast_log(f"[保活] 步骤4: 目标数为0，仅执行检测清理")

        total_checked = len(active_tokens) + disabled_checked
        newly_disabled = len(quota_limited) if quota_action == "disable" else 0
        disabled_total = len(disabled_list) - reenable_count + newly_disabled
        result = {
            "timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
            "total_checked": total_checked,
            "total_available": len(local_tokens),
            "alive": len(alive_list),
            "dead_401": len(dead_401),
            "quota_limited": len(quota_limited),
            "disabled": newly_disabled,
            "disabled_total": disabled_total,
            "error": len(error_list),
            "reenabled": reenable_count,
            "registered": registered,
            "skipped": len(skipped_tokens),
            "dead": len(dead_401),
        }
        _keepalive_status["last_result"] = result
        append_keepalive_history(dict(result))
        broadcast_log(f"[保活] ═══ 本轮完成: 检测 {total_checked} | 存活 {result['alive']} | "
                       f"401 {result['dead_401']} | 限额 {result['quota_limited']} | "
                       f"新禁用 {newly_disabled} / 累计禁用 {disabled_total} | "
                       f"恢复 {reenable_count} | 补充 {registered} ═══")

        try:
            from src.core.notifier import send_webhook, build_keepalive_summary, should_notify
            if should_notify(result):
                summary = build_keepalive_summary(result, cfg)
                wh_result = send_webhook("保活异常通知", summary, cfg)
                if wh_result["ok"]:
                    broadcast_log(f"[保活] 📤 Webhook 推送成功")
                else:
                    broadcast_log(f"[保活] ⚠️ Webhook 推送失败: {wh_result['detail']}")
        except Exception as e:
            broadcast_log(f"[保活] ⚠️ Webhook 推送异常: {e}")

        complete_log_session()
        _keepalive_stop_event.wait(timeout=interval)

    with _keepalive_lock:
        _keepalive_running = False
    broadcast_log("[保活] 保活循环已停止")
    complete_log_session()

def start_keepalive():
    global _keepalive_running
    with _keepalive_lock:
        if _keepalive_running:
            return False
        _keepalive_running = True
        _keepalive_stop_event.clear()
    t = threading.Thread(target=_keepalive_loop, daemon=True, name="keepalive")
    t.start()
    return True

def stop_keepalive():
    global _keepalive_running
    _keepalive_stop_event.set()
    with _keepalive_lock:
        _keepalive_running = False
