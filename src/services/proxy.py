import requests

from src.utils.config import read_config

FIXED_PROXY_MODE = "fixed"
SINGBOX_PROXY_MODE = "singbox"
SINGBOX_TASK_PROXY = "singbox://"
DEFAULT_SINGBOX_LISTEN_PORT = 10810
DEFAULT_SINGBOX_API_PORT = 9090


def _load_proxy_config(cfg=None):
    return cfg if isinstance(cfg, dict) else read_config()


def get_proxy_mode(cfg=None):
    config = _load_proxy_config(cfg)
    mode = str(config.get("proxy_mode") or FIXED_PROXY_MODE).strip().lower()
    if mode == SINGBOX_PROXY_MODE:
        return SINGBOX_PROXY_MODE
    return FIXED_PROXY_MODE


def get_fixed_proxy(cfg=None):
    config = _load_proxy_config(cfg)
    proxy = str(config.get("proxy") or "").strip()
    return proxy or None


def get_task_proxy(cfg=None):
    if get_proxy_mode(cfg) == SINGBOX_PROXY_MODE:
        return SINGBOX_TASK_PROXY
    return get_fixed_proxy(cfg)


def get_request_proxy(cfg=None, require_singbox=False):
    config = _load_proxy_config(cfg)
    task_proxy = get_task_proxy(config)
    if task_proxy != SINGBOX_TASK_PROXY:
        return task_proxy
    return _resolve_singbox_proxy(config, require_singbox=require_singbox)


def build_requests_proxies(proxy):
    if not proxy:
        return None
    value = proxy if "://" in proxy else f"http://{proxy}"
    return {"http": value, "https": value}


def _resolve_singbox_proxy(cfg=None, require_singbox=False):
    config = _load_proxy_config(cfg)
    listen_port = _get_port(config.get("singbox_listen_port"), DEFAULT_SINGBOX_LISTEN_PORT)
    api_port = _get_port(config.get("singbox_api_port"), DEFAULT_SINGBOX_API_PORT)

    if _is_singbox_ready(api_port):
        return f"http://127.0.0.1:{listen_port}"
    if require_singbox:
        raise RuntimeError("当前代理模式为 SingBox，但 sing-box 未启动")
    return None


def _get_port(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _is_singbox_ready(api_port):
    try:
        response = requests.get(f"http://127.0.0.1:{api_port}/proxies", timeout=1.5)
        if not response.ok:
            return False
        data = response.json()
        return isinstance(data, dict) and isinstance(data.get("proxies"), dict)
    except Exception:
        return False
