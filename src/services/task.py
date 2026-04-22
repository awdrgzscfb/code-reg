import queue
import threading
import multiprocessing
import concurrent.futures
import os
import json
import time

from src.services.logger import broadcast_log, start_log_session, complete_log_session
from src.services.cpa_sync import get_cpa_config, build_sync_status, cpa_session, set_remote_disabled
from src.services.proxy import SINGBOX_TASK_PROXY, get_request_proxy, get_task_proxy
from src.utils.account import TOKEN_DIR, mark_synced, mark_from_remote

_task_lock = threading.Lock()
_task_running = False
_task_progress = {"total": 0, "done": 0, "success": 0, "fail": 0}

_task_process = None
_task_log_queue = None

_last_bisync_result = None


def _push_task_message(log_q, message):
    try:
        log_q.put_nowait(message)
    except Exception:
        pass


def _set_task_progress(payload):
    global _task_progress
    with _task_lock:
        _task_progress = {**_task_progress, **payload}


def _log_singbox_runtime(context, proxy):
    if proxy != "singbox://":
        return
    try:
        from src.services.singbox import format_runtime_node_log
        broadcast_log(format_runtime_node_log(context))
    except Exception as exc:
        broadcast_log(f"[SingBox] {context}: 节点状态读取失败 - {exc}")

def _task_subprocess(log_q, count, workers, proxy):
    import sys, io

    class _QueueWriter(io.TextIOBase):
        def __init__(self, real):
            self._real = real
        def write(self, s):
            if s and s.strip():
                for line in s.rstrip("\n\r").split("\n"):
                    if line.strip():
                        _push_task_message(log_q, line)
            return self._real.write(s)
        def flush(self):
            return self._real.flush()

    sys.stdout = _QueueWriter(sys.__stdout__)
    try:
        import importlib
        from src.core import config_loader
        importlib.reload(config_loader)
        _push_task_message(log_q, {
            "type": "progress",
            "payload": {"total": count, "done": 0, "success": 0, "fail": 0},
        })
        config_loader.run_batch(
            total_accounts=count,
            output_file="data/registered_accounts.txt",
            max_workers=workers,
            proxy=proxy,
            progress_callback=lambda payload: _push_task_message(log_q, {
                "type": "progress",
                "payload": payload,
            }),
        )
    except Exception as e:
        print(f"[ERROR] 任务异常: {e}")

def _log_reader(log_q):
    global _task_running, _task_process, _task_log_queue
    while True:
        try:
            msg = log_q.get(timeout=1)
        except queue.Empty:
            if _task_process is None or not _task_process.is_alive():
                break
            continue
        if isinstance(msg, dict) and msg.get("type") == "progress":
            payload = msg.get("payload") or {}
            if isinstance(payload, dict):
                _set_task_progress(payload)
            continue
        broadcast_log(msg if isinstance(msg, str) else str(msg))
    # 收尾：如果 stop 已经清理过，这里的操作是幂等的
    need_cleanup = False
    with _task_lock:
        if _task_running:
            _task_running = False
            need_cleanup = True
    if need_cleanup:
        _task_process = None
        _task_log_queue = None
        broadcast_log("__TASK_DONE__")
        complete_log_session()

def start_registration_task(count, workers, proxy):
    global _task_running, _task_process, _task_log_queue, _task_progress
    with _task_lock:
        if _task_running:
            return False, "任务正在运行中"
    if count <= 0:
        return False, "注册数量必须大于 0"
    if workers <= 0:
        return False, "并发数必须大于 0"

    proxy = proxy or get_task_proxy()
    if proxy == SINGBOX_TASK_PROXY:
        get_request_proxy(require_singbox=True)
    _task_progress = {"total": count, "done": 0, "success": 0, "fail": 0}
    _task_log_queue = multiprocessing.Queue(maxsize=1000)
    _log_singbox_runtime("注册启动前", proxy)
    _task_process = multiprocessing.Process(
        target=_task_subprocess,
        args=(_task_log_queue, count, workers, proxy),
        daemon=True,
    )
    _task_running = True
    start_log_session("register")
    _task_process.start()
    threading.Thread(target=_log_reader, args=(_task_log_queue,), daemon=True).start()
    return True, None

def stop_registration_task():
    global _task_running, _task_process, _task_log_queue
    if _task_process and _task_process.is_alive():
        _task_process.kill()
        _task_process.join(timeout=2)
    with _task_lock:
        _task_running = False
    _task_process = None
    _task_log_queue = None
    broadcast_log("⚠️ 任务已停止")
    complete_log_session()

def get_task_status():
    return {
        "running": _task_running,
        "progress": _task_progress,
        "last_bisync": _last_bisync_result,
    }

def start_bisync_cpa_task():
    """双向同步：上传本地新建 → 下载仅远程；保留 remote_deleted 供用户处置。"""
    global _task_running, _last_bisync_result
    with _task_lock:
        if _task_running:
            return False, "有任务正在运行中"

    try:
        base_url, token, proxy = get_cpa_config()
    except RuntimeError as exc:
        return False, str(exc)
    if not base_url or not token:
        return False, "请先配置 CPA 地址和 Token"

    started_at = time.time()

    def _finish(result):
        global _task_running, _last_bisync_result
        result["started_at"] = started_at
        result["finished_at"] = time.time()
        _last_bisync_result = result
        with _task_lock:
            _task_running = False
        broadcast_log("__TASK_DONE__")
        complete_log_session()

    def _run_bisync():
        start_log_session("cpasync")

        api_base = f"{base_url}/v0/management/auth-files"
        lock = threading.Lock()

        broadcast_log("[CPA 同步] 正在查询同步状态...")

        try:
            sync_info = build_sync_status(base_url, token, proxy)
        except Exception as e:
            broadcast_log(f"[CPA 同步] ❌ 获取同步状态失败: {e}")
            _finish({
                "ok": False,
                "error": f"获取同步状态失败: {e}",
                "uploaded": 0, "upload_failed": 0,
                "downloaded": 0, "download_failed": 0,
                "remote_deleted": 0,
                "disabled_aligned": 0, "disabled_align_failed": 0,
            })
            return

        summary = sync_info["summary"]
        broadcast_log(
            f"[CPA 同步] 本地 {sync_info['local']} · 远程 {sync_info['remote']} | "
            f"已同步 {summary.get('synced', 0)} · 待上传 {summary.get('pending_upload', 0)} · "
            f"仅远程 {summary.get('remote_only', 0)} · 远程已删除 {summary.get('remote_deleted', 0)}"
        )

        to_upload = [a["name"] for a in sync_info["accounts"] if a["status"] == "pending_upload"]
        to_download = [a["name"] for a in sync_info["accounts"] if a["status"] == "remote_only"]
        remote_deleted = [a["name"] for a in sync_info["accounts"] if a["status"] == "remote_deleted"]
        disabled_mismatch = [
            a for a in sync_info["accounts"]
            if a["status"] == "synced"
            and a.get("local_disabled") is not None
            and a.get("remote_disabled") is not None
            and a["local_disabled"] != a["remote_disabled"]
        ]

        if remote_deleted:
            broadcast_log(f"[CPA 同步] ⚠️ 检测到 {len(remote_deleted)} 个账号在远程已被删除（本地保留，不会自动重传）:")
            for name in remote_deleted[:20]:
                broadcast_log(f"    · {name}")
            if len(remote_deleted) > 20:
                broadcast_log(f"    … 还有 {len(remote_deleted) - 20} 个")
            broadcast_log("[CPA 同步] 如需重传请在账号库中删除这些本地文件后再次同步。")

        if not to_upload and not to_download and not disabled_mismatch:
            broadcast_log("[CPA 同步] ✅ 本地与远程一致，无需操作")
            _finish({
                "ok": True,
                "error": None,
                "uploaded": 0, "upload_failed": 0,
                "downloaded": 0, "download_failed": 0,
                "remote_deleted": len(remote_deleted),
                "disabled_aligned": 0, "disabled_align_failed": 0,
            })
            return

        uploaded = 0
        upload_failed = 0
        downloaded = 0
        download_failed = 0
        disabled_aligned = 0
        disabled_align_failed = 0

        os.makedirs(TOKEN_DIR, exist_ok=True)

        def upload_one(name):
            nonlocal uploaded, upload_failed
            fname = f"{name}.json"
            fpath = os.path.join(TOKEN_DIR, fname)
            try:
                s = cpa_session(proxy)
                with open(fpath, "rb") as f:
                    data = f.read()
                r = s.post(api_base,
                           files={"file": (fname, data, "application/json")},
                           headers={"Authorization": f"Bearer {token}"},
                           timeout=15)
                with lock:
                    if r.status_code in (200, 201):
                        uploaded += 1
                        mark_synced(name)
                        broadcast_log(f"  ⬆️ 上传成功: {name}")
                    elif r.status_code == 409:
                        uploaded += 1
                        mark_synced(name)
                        broadcast_log(f"  ⏭️ 已存在跳过: {name}")
                    else:
                        upload_failed += 1
                        broadcast_log(f"  ❌ 上传失败: {name} ({r.status_code})")
            except Exception as e:
                with lock:
                    upload_failed += 1
                    broadcast_log(f"  ❌ 上传异常: {name} - {e}")

        def download_one(name):
            nonlocal downloaded, download_failed
            fname = f"{name}.json"
            dst = os.path.join(TOKEN_DIR, fname)
            if os.path.isfile(dst):
                broadcast_log(f"  ⏭️ 本地已存在，跳过: {name}")
                return
            try:
                s = cpa_session(proxy)
                r = s.get(f"{api_base}/download",
                          params={"name": fname},
                          headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                          timeout=15)
                r.raise_for_status()
                acc_data = r.json()
                if acc_data.get("type") != "codex":
                    broadcast_log(f"  ⏭️ 跳过非 codex 类型: {name}")
                    return
                with open(dst, "w", encoding="utf-8") as f:
                    json.dump(acc_data, f, ensure_ascii=False, indent=2)
                with lock:
                    downloaded += 1
                    mark_from_remote(name)
                    broadcast_log(f"  ⬇️ 拉取成功: {name}")
            except Exception as e:
                with lock:
                    download_failed += 1
                    broadcast_log(f"  ❌ 拉取失败: {name} - {e}")

        if to_upload:
            broadcast_log(f"[CPA 同步] 开始上传 {len(to_upload)} 个本地文件...")
            with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
                list(ex.map(upload_one, to_upload))

        if to_download:
            broadcast_log(f"[CPA 同步] 开始拉取 {len(to_download)} 个远程文件...")
            with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
                list(ex.map(download_one, to_download))

        if disabled_mismatch:
            broadcast_log(
                f"[CPA 同步] 对齐 {len(disabled_mismatch)} 个启用/禁用状态不一致的账号（以本地为准）..."
            )
            for entry in disabled_mismatch:
                name = entry["name"]
                target = bool(entry["local_disabled"])
                ok, err = set_remote_disabled(base_url, token, name, target, proxy)
                if ok:
                    disabled_aligned += 1
                    flag = "⏸️" if target else "▶️"
                    broadcast_log(f"  {flag} 已对齐 {'禁用' if target else '启用'}: {name}")
                else:
                    disabled_align_failed += 1
                    broadcast_log(f"  ❌ 对齐失败: {name} - {err}")

        broadcast_log(
            f"[CPA 同步] 完成: ⬆️ {uploaded} 上传 / ❌ {upload_failed} 失败 · "
            f"⬇️ {downloaded} 拉取 / ❌ {download_failed} 失败 · "
            f"🔄 {disabled_aligned} 状态对齐 / ❌ {disabled_align_failed} 失败"
        )
        _finish({
            "ok": upload_failed == 0 and download_failed == 0 and disabled_align_failed == 0,
            "error": None,
            "uploaded": uploaded, "upload_failed": upload_failed,
            "downloaded": downloaded, "download_failed": download_failed,
            "remote_deleted": len(remote_deleted),
            "disabled_aligned": disabled_aligned,
            "disabled_align_failed": disabled_align_failed,
        })

    _task_running = True
    threading.Thread(target=_run_bisync, daemon=True).start()
    return True, None


def _retry_oauth_subprocess(log_q, accounts, proxy):
    import sys, io

    class _QueueWriter(io.TextIOBase):
        def __init__(self, real):
            self._real = real
        def write(self, s):
            if s and s.strip():
                for line in s.rstrip("\n\r").split("\n"):
                    if line.strip():
                        _push_task_message(log_q, line)
            return self._real.write(s)
        def flush(self):
            return self._real.flush()

    sys.stdout = _QueueWriter(sys.__stdout__)
    try:
        import importlib
        from src.core import config_loader
        importlib.reload(config_loader)
        config_loader.retry_oauth_for_accounts(accounts, proxy=proxy)
    except Exception as e:
        print(f"[ERROR] OAuth 重试异常: {e}")


def start_retry_oauth_task(accounts, proxy=None):
    global _task_running, _task_process, _task_log_queue
    with _task_lock:
        if _task_running:
            return False, "有任务正在运行中"

    proxy = proxy or get_request_proxy(require_singbox=True)
    _task_log_queue = multiprocessing.Queue(maxsize=1000)
    _task_process = multiprocessing.Process(
        target=_retry_oauth_subprocess,
        args=(_task_log_queue, accounts, proxy),
        daemon=True,
    )
    _task_running = True
    start_log_session("retry_oauth")
    _task_process.start()
    threading.Thread(target=_log_reader, args=(_task_log_queue,), daemon=True).start()
    return True, None
