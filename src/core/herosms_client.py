"""
HeroSMS API Client
https://hero-sms.com/stubs/handler_api.php
"""

import json
import logging
import os
import threading
import time

import requests

logger = logging.getLogger(__name__)

SMS_PROVIDER_CONFIGS = {
    "herosms": {
        "label": "HeroSMS",
        "base_url": "https://hero-sms.com/stubs/handler_api.php",
        "api_key_field": "herosms_api_key",
        "service_field": "herosms_service",
        "country_field": "herosms_country",
        "max_price_field": "herosms_max_price",
    },
    "smsbower": {
        "label": "SMS Bower",
        "base_url": "https://smsbower.page/stubs/handler_api.php",
        "api_key_field": "smsbower_api_key",
        "service_field": "smsbower_service",
        "country_field": "smsbower_country",
        "max_price_field": "smsbower_max_price",
    },
}


def resolve_sms_provider_config(cfg=None, provider=None):
    cfg = cfg or {}
    resolved_provider = str(provider or cfg.get("sms_provider") or "herosms").strip().lower()
    if resolved_provider not in SMS_PROVIDER_CONFIGS:
        resolved_provider = "herosms"
    meta = SMS_PROVIDER_CONFIGS[resolved_provider]
    try:
        country = int(cfg.get(meta["country_field"], 187) or 187)
    except (TypeError, ValueError):
        country = 187
    return {
        "provider": resolved_provider,
        "label": meta["label"],
        "base_url": meta["base_url"],
        "api_key": str(cfg.get(meta["api_key_field"]) or "").strip(),
        "service": str(cfg.get(meta["service_field"]) or "dr").strip() or "dr",
        "country": country,
        "max_price_raw": cfg.get(meta["max_price_field"], -1),
    }


class HeroSMSClient:
    """Client for the HeroSMS virtual number service."""

    def __init__(self, api_key: str, proxy: str = None, provider: str = "herosms", base_url: str = None):
        self.api_key = api_key
        self.provider = provider
        meta = SMS_PROVIDER_CONFIGS.get(provider, SMS_PROVIDER_CONFIGS["herosms"])
        self.provider_label = meta["label"]
        self.base_url = (base_url or meta["base_url"]).strip()
        self.proxies = None
        if proxy:
            self.proxies = {"http": proxy, "https": proxy}

    # ── helpers ──────────────────────────────────────────────

    def _get(self, params: dict, needs_key: bool = True, timeout: int = 30) -> requests.Response:
        """Send a GET request to the HeroSMS API."""
        if needs_key:
            params["api_key"] = self.api_key
        logger.debug("%s GET %s", self.provider_label, params)
        resp = requests.get(self.base_url, params=params, timeout=timeout, proxies=self.proxies)
        resp.raise_for_status()
        return resp

    # ── public methods ───────────────────────────────────────

    def get_balance(self) -> float:
        """
        GET ?action=getBalance&api_key=...
        Response: "ACCESS_BALANCE:100.5"
        """
        resp = self._get({"action": "getBalance"})
        text = resp.text.strip()
        if text.startswith("ACCESS_BALANCE:"):
            return float(text.split(":", 1)[1])
        raise ValueError(f"Unexpected balance response: {text}")

    def get_services(self, country=None, lang: str = "cn") -> list:
        """
        GET ?action=getServicesList&lang=cn[&country=X]
        Response: {"status":"success","services":[{"code":"dr","name":"OpenAI"},...]}
        """
        params = {"action": "getServicesList", "lang": lang}
        if country is not None:
            params["country"] = country
        resp = self._get(params, needs_key=False)
        data = resp.json()
        if isinstance(data, dict) and data.get("status") == "success":
            return data.get("services", [])
        if isinstance(data, list):
            return data
        raise ValueError(f"Unexpected services response: {resp.text[:200]}")

    def get_countries(self) -> list:
        """
        GET ?action=getCountries  (no api_key needed)
        Response: [{"id":187,"rus":"США","eng":"USA","chn":"美国（物理)","visible":1,...},...]
        """
        resp = self._get({"action": "getCountries"}, needs_key=False)
        data = resp.json()
        if isinstance(data, list):
            return data
        raise ValueError(f"Unexpected countries response: {resp.text[:200]}")

    def get_active_activations(self, start=0, limit=20) -> list:
        """
        GET ?action=getActiveActivations&api_key=...&start=0&limit=20
        Returns list of active activations with smsCode, smsText, etc.
        """
        resp = self._get({"action": "getActiveActivations", "start": start, "limit": limit})
        data = resp.json()
        if isinstance(data, dict) and data.get("status") == "success":
            return data.get("data", [])
        if isinstance(data, dict) and "data" in data:
            return data.get("data", [])
        return []

    def request_resend_sms(self, activation_id: str) -> str:
        """
        setStatus with status=3 — request resending of SMS from HeroSMS side.
        """
        return self.set_status(activation_id, 3)

    def get_prices(self, service=None, country=None) -> dict:
        """
        GET ?action=getPrices&api_key=...&service=X&country=Y
        """
        params = {"action": "getPrices"}
        if service is not None:
            params["service"] = service
        if country is not None:
            params["country"] = country
        resp = self._get(params)
        return resp.json()

    def request_number(self, service: str, country: int, max_price: float = None) -> dict:
        """优先 getNumberV2 (JSON)，失败回退 getNumber (text)，都失败抛 ValueError。

        统一返回 dict: {activationId, phoneNumber, countryPhoneCode, activationCost, ...}
        v1 缺的字段填空字符串，号码本身已含国家码，调用方拼 "+" 前缀即可。
        """
        params_common = {"service": service, "country": country}
        if max_price and max_price > 0:
            params_common["maxPrice"] = max_price

        # ── 优先 V2 (JSON) ──────────────────────────────────
        try:
            params = {"action": "getNumberV2", **params_common}
            resp = self._get(params)
            try:
                data = resp.json()
            except (json.JSONDecodeError, ValueError):
                data = None
            if isinstance(data, dict) and "activationId" in data:
                logger.info(
                    "HeroSMS V2 number obtained: id=%s phone=%s cost=%s",
                    data.get("activationId"), data.get("phoneNumber"), data.get("activationCost"),
                )
                return data
            v2_err = f"unexpected V2 response: {resp.text.strip()[:200]}"
        except Exception as exc:
            v2_err = str(exc)
        logger.warning("%s getNumberV2 failed (%s), falling back to getNumber", self.provider_label, v2_err)

        # ── Fallback v1 (text: ACCESS_NUMBER:<id>:<number>) ─
        try:
            params = {"action": "getNumber", **params_common}
            resp = self._get(params)
            text = resp.text.strip()
            if text.startswith("ACCESS_NUMBER:"):
                parts = text.split(":", 2)
                if len(parts) == 3:
                    activation_id, raw_number = parts[1], parts[2]
                    logger.info("HeroSMS V1 number obtained: id=%s phone=%s", activation_id, raw_number)
                    return {
                        "activationId": activation_id,
                        "phoneNumber": raw_number,
                        "countryPhoneCode": "",
                        "countryCode": "",
                        "activationCost": None,
                    }
            raise ValueError(f"unexpected V1 response: {text[:200]}")
        except Exception as exc:
            raise ValueError(
                f"Failed to request number — V2: {v2_err}; V1: {exc}"
            )

    def get_status(self, activation_id: str) -> dict:
        """
        GET ?action=getStatus&api_key=...&id=X
        Response: "STATUS_WAIT_CODE" or "STATUS_OK:123456" etc.
        """
        resp = self._get({"action": "getStatus", "id": activation_id})
        text = resp.text.strip()

        if text == "STATUS_WAIT_CODE":
            return {"status": "wait_code"}
        if text == "STATUS_WAIT_RETRY":
            return {"status": "wait_retry"}
        if text == "STATUS_WAIT_RESEND":
            return {"status": "wait_resend"}
        if text.startswith("STATUS_OK:"):
            code = text.split(":", 1)[1]
            return {"status": "ok", "code": code}
        if text == "STATUS_CANCEL":
            return {"status": "cancel"}

        return {"status": "unknown", "raw": text}

    def set_status(self, activation_id: str, status: int) -> str:
        """
        GET ?action=setStatus&api_key=...&id=X&status=Y
        status: 1=sms sent, 6=complete, 8=cancel
        Response: "ACCESS_RETRY_GET" or "ACCESS_ACTIVATION" or "ACCESS_CANCEL"
        """
        resp = self._get({"action": "setStatus", "id": activation_id, "status": status})
        text = resp.text.strip()
        logger.debug("HeroSMS setStatus(%s, %s) -> %s", activation_id, status, text)
        return text

    def cancel_activation(self, activation_id: str) -> bool:
        """
        GET ?action=cancelActivation&api_key=...&id=X
        Returns True on 204 or success, False on error.
        Also tries setStatus with status=8 as fallback.
        """
        try:
            resp = self._get({"action": "cancelActivation", "id": activation_id})
            if resp.status_code == 204 or "ACCESS_CANCEL" in resp.text:
                logger.info("HeroSMS activation %s cancelled via cancelActivation", activation_id)
                return True
        except Exception as exc:
            logger.warning("cancelActivation failed for %s: %s", activation_id, exc)

        # Fallback: setStatus 8
        try:
            result = self.set_status(activation_id, 8)
            if "ACCESS_CANCEL" in result:
                logger.info("HeroSMS activation %s cancelled via setStatus(8)", activation_id)
                return True
        except Exception as exc:
            logger.warning("setStatus(8) fallback failed for %s: %s", activation_id, exc)

        return False

    def finish_activation(self, activation_id: str) -> bool:
        """
        GET ?action=finishActivation&api_key=...&id=X
        Returns True on success.
        """
        try:
            resp = self._get({"action": "finishActivation", "id": activation_id})
            text = resp.text.strip()
            if resp.status_code in (200, 204) or "ACCESS" in text:
                logger.info("HeroSMS activation %s finished", activation_id)
                return True
            logger.warning("finishActivation unexpected response: %s", text)
            return False
        except Exception as exc:
            logger.warning("finishActivation failed for %s: %s", activation_id, exc)
            return False

    def wait_for_code(self, activation_id: str, timeout: int = 180, poll_interval: int = 3,
                      used_codes: set = None, openai_resend_fn=None):
        """
        Enhanced polling with resend logic:
        - Poll getStatus every *poll_interval* seconds (default 3s)
        - Every 30s: request SMS resend from HeroSMS (setStatus=3)
        - Also check getActiveActivations as fallback to catch codes getStatus might miss
        - At 90s: trigger OpenAI phone-otp/resend (if callback provided), then continue
        - If *used_codes* is provided, skip codes already in the set (for phone reuse)
        """
        deadline = time.time() + timeout
        start_time = time.time()
        attempt = 0
        last_herosms_resend = start_time  # track last HeroSMS resend request
        openai_resent = False  # only resend from OpenAI once

        while time.time() < deadline:
            attempt += 1
            elapsed = time.time() - start_time

            # ── Check getStatus (primary) ──
            try:
                result = self.get_status(activation_id)
                status = result.get("status")
                if status == "ok":
                    code = result.get("code", "")
                    if used_codes is not None and code in used_codes:
                        logger.debug("HeroSMS code %s already used, keep waiting...", code)
                    else:
                        logger.info("HeroSMS code received via getStatus: %s (attempt %d)", code, attempt)
                        return code
                elif status == "cancel":
                    logger.warning("HeroSMS activation cancelled while waiting")
                    return None
            except Exception as exc:
                logger.warning("wait_for_code getStatus error: %s", exc)

            # ── Fallback: check getActiveActivations for smsCode ──
            try:
                activations = self.get_active_activations()
                for act in activations:
                    if str(act.get("activationId")) == str(activation_id):
                        sms_code = (act.get("smsCode") or "").strip()
                        if sms_code and sms_code not in ("", "null", "None"):
                            if used_codes is not None and sms_code in used_codes:
                                logger.debug("HeroSMS activations code %s already used", sms_code)
                            else:
                                logger.info("HeroSMS code received via activations: %s", sms_code)
                                return sms_code
                        break
            except Exception as exc:
                logger.debug("getActiveActivations check failed: %s", exc)

            # ── At 90s: trigger OpenAI resend, then HeroSMS resend ──
            if not openai_resent and elapsed >= 90 and openai_resend_fn:
                logger.info("90s elapsed, triggering OpenAI phone-otp/resend...")
                try:
                    openai_resend_fn()
                    print(f"[{self.provider_label}] 已触发 OpenAI 重新发送验证码")
                except Exception as exc:
                    logger.warning("OpenAI resend failed: %s", exc)
                openai_resent = True
                # Also request HeroSMS resend after OpenAI resend
                try:
                    self.request_resend_sms(activation_id)
                    last_herosms_resend = time.time()
                    logger.debug("HeroSMS resend requested after OpenAI resend")
                except Exception as exc:
                    logger.debug("HeroSMS resend failed: %s", exc)

            # ── Every 30s: request HeroSMS SMS resend (setStatus=3) ──
            elif time.time() - last_herosms_resend >= 30:
                try:
                    self.request_resend_sms(activation_id)
                    last_herosms_resend = time.time()
                    logger.debug("HeroSMS resend requested (%.0fs elapsed)", elapsed)
                except Exception as exc:
                    logger.debug("HeroSMS resend failed: %s", exc)

            remaining = int(deadline - time.time())
            logger.debug("HeroSMS waiting... elapsed=%.0fs remaining=%ds (attempt %d)", elapsed, remaining, attempt)
            time.sleep(poll_interval)

        logger.warning("HeroSMS wait_for_code timed out after %ds", timeout)
        return None


# ── phone number reuse cache (memory + disk persistence) ─────

_phone_cache_lock = threading.Lock()
_phone_verify_lock = threading.Lock()  # serializes entire phone verification flow across threads
_phone_cache = None  # dict: {phone_number, activation_id, acquired_at, use_count, used_codes: set, client}
_PHONE_LIFETIME = 20 * 60  # 20 minutes
_PHONE_CACHE_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "data", ".herosms_phone_cache.json",
)


def is_phone_cache_alive():
    """跨进程检查 HeroSMS 手机号缓存是否仍可复用（不影响内存状态）。

    返回 (alive: bool, info: dict)。info 含 phone_number / use_count /
    remaining_seconds，便于日志展示。alive=False 表示已过期或文件不存在。
    """
    info = {"phone_number": "", "use_count": 0, "remaining_seconds": 0}
    if not os.path.exists(_PHONE_CACHE_FILE):
        return False, info
    try:
        import json as _json
        with open(_PHONE_CACHE_FILE, "r", encoding="utf-8") as f:
            data = _json.load(f)
        elapsed = time.time() - data.get("acquired_at", 0)
        remaining = _PHONE_LIFETIME - elapsed
        info["phone_number"] = data.get("phone_number", "")
        info["use_count"] = data.get("use_count", 0)
        info["remaining_seconds"] = max(0, int(remaining))
        return remaining > 0, info
    except Exception:
        return False, info


def _save_phone_cache_to_disk():
    """Persist current phone cache to disk so it survives across subprocess restarts."""
    if _phone_cache is None:
        try:
            if os.path.exists(_PHONE_CACHE_FILE):
                os.remove(_PHONE_CACHE_FILE)
        except Exception:
            pass
        return
    data = {
        "phone_number": _phone_cache["phone_number"],
        "activation_id": _phone_cache["activation_id"],
        "acquired_at": _phone_cache["acquired_at"],
        "use_count": _phone_cache["use_count"],
        "used_codes": list(_phone_cache["used_codes"]),
        "provider": _phone_cache.get("provider", "herosms"),
    }
    try:
        import json as _json
        with open(_PHONE_CACHE_FILE, "w", encoding="utf-8") as f:
            _json.dump(data, f, ensure_ascii=False)
    except Exception as exc:
        logger.debug("Failed to save phone cache to disk: %s", exc)


def _load_phone_cache_from_disk(api_key, proxy=None, provider="herosms", base_url=None):
    """Load phone cache from disk (for cross-process reuse). Returns cache dict or None."""
    global _phone_cache
    if not os.path.exists(_PHONE_CACHE_FILE):
        return None
    try:
        import json as _json
        with open(_PHONE_CACHE_FILE, "r", encoding="utf-8") as f:
            data = _json.load(f)
        if str(data.get("provider") or "herosms").strip().lower() != str(provider or "herosms").strip().lower():
            return None
        elapsed = time.time() - data["acquired_at"]
        if elapsed >= _PHONE_LIFETIME:
            os.remove(_PHONE_CACHE_FILE)
            return None
        # Recreate the client for the cached activation
        client = HeroSMSClient(api_key, proxy=proxy, provider=provider, base_url=base_url)
        _phone_cache = {
            "phone_number": data["phone_number"],
            "activation_id": data["activation_id"],
            "acquired_at": data["acquired_at"],
            "use_count": data.get("use_count", 0),
            "used_codes": set(data.get("used_codes", [])),
            "provider": provider,
            "client": client,
        }
        logger.info("Loaded phone cache from disk: %s (%.0fs remaining)",
                     data["phone_number"], _PHONE_LIFETIME - elapsed)
        return _phone_cache
    except Exception as exc:
        logger.debug("Failed to load phone cache from disk: %s", exc)
        return None


def _get_cached_phone():
    """Return cached phone info if still valid (within 20 min), else None."""
    global _phone_cache
    if _phone_cache is None:
        return None
    elapsed = time.time() - _phone_cache["acquired_at"]
    if elapsed >= _PHONE_LIFETIME:
        logger.info("Phone cache expired (%.0fs elapsed)", elapsed)
        _phone_cache = None
        _save_phone_cache_to_disk()
        return None
    return _phone_cache


def _phone_remaining_seconds():
    """Return remaining seconds for the cached phone, or 0."""
    if _phone_cache is None:
        return 0
    return max(0, _PHONE_LIFETIME - (time.time() - _phone_cache["acquired_at"]))


def _invalidate_phone_cache(reason=""):
    """仅清本地缓存，不主动结束 HeroSMS 远程激活。

    远程号码会在 20 分钟生命周期内自然结束，这段时间用户可以拿同一号码做
    其他服务（Gmail/Discord 等）的验证，不浪费。
    """
    global _phone_cache
    if _phone_cache is None:
        return
    logger.info("Invalidating local phone cache: %s", reason)
    _phone_cache = None
    _save_phone_cache_to_disk()


def _format_remaining_time(seconds):
    """Format seconds into human-readable string."""
    m, s = divmod(int(seconds), 60)
    return f"{m}分{s}秒" if m > 0 else f"{s}秒"


def _is_phone_limit_error(resp):
    """Check if OpenAI response indicates phone number usage limit reached."""
    try:
        text = resp.text.lower()
        for kw in ["limit", "already", "too many", "exceeded", "maximum", "上限", "已达"]:
            if kw in text:
                return True
    except Exception:
        pass
    return False


# ── convenience function ─────────────────────────────────────


def handle_add_phone_with_herosms(session, auth_url, device_id, proxy=None, ua=None, impersonate=None):
    """
    Called when add-phone is encountered during registration.
    Supports phone number reuse within a 20-minute window.

    The entire verification flow is serialized via _phone_verify_lock so that
    concurrent threads don't race for the same phone/SMS code.
    """
    global _phone_cache
    import json as _json

    # ── 1. Read config ──────────────────────────────────────
    _root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    config_path = os.path.join(_root, "config.json")
    cfg = {}
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                cfg = _json.load(f)
        except Exception:
            pass

    provider_cfg = resolve_sms_provider_config(cfg)
    provider = provider_cfg["provider"]
    provider_label = provider_cfg["label"]
    base_url = provider_cfg["base_url"]
    api_key = provider_cfg["api_key"]
    service = provider_cfg["service"]
    country = provider_cfg["country"]
    max_price_raw = provider_cfg["max_price_raw"]
    try:
        max_price = float(max_price_raw) if max_price_raw is not None else -1
    except (TypeError, ValueError):
        max_price = -1

    if not api_key:
        logger.warning("%s api_key not configured; skipping phone step", provider_label)
        return False

    herosms_proxy = proxy
    if herosms_proxy and herosms_proxy.startswith("singbox://"):
        herosms_proxy = None

    # ── Common headers ──────────────────────────────────────
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Origin": auth_url.rstrip("/"),
        "Referer": f"{auth_url.rstrip('/')}/add-phone",
    }
    if ua:
        headers["User-Agent"] = ua
    if device_id:
        headers["oai-device-id"] = device_id

    send_url = f"{auth_url.rstrip('/')}/api/accounts/add-phone/send"
    validate_url = f"{auth_url.rstrip('/')}/api/accounts/phone-otp/validate"
    resend_url = f"{auth_url.rstrip('/')}/api/accounts/phone-otp/resend"

    def _openai_resend():
        kw = {"headers": headers, "timeout": 30}
        if impersonate:
            kw["impersonate"] = impersonate
        r = session.post(resend_url, **kw)
        print(f"[{provider_label}] OpenAI phone-otp/resend -> {r.status_code}")

    # ══════════════════════════════════════════════════════════
    # Serialize: only one thread does phone verification at a time.
    # This prevents two threads from racing for the same SMS code.
    # ══════════════════════════════════════════════════════════
    print(f"[{provider_label}] 等待手机验证锁...")
    with _phone_verify_lock:
        return _do_phone_verify(
            session=session, api_key=api_key, service=service, country=country,
            max_price=max_price, herosms_proxy=herosms_proxy,
            headers=headers, send_url=send_url, validate_url=validate_url,
            impersonate=impersonate, openai_resend_fn=_openai_resend,
            provider=provider, provider_label=provider_label, base_url=base_url,
        )


def _do_phone_verify(*, session, api_key, service, country, max_price,
                     herosms_proxy, headers, send_url, validate_url,
                     impersonate, openai_resend_fn, provider, provider_label, base_url):
    """Inner function that runs while holding _phone_verify_lock."""
    global _phone_cache

    # ── Try to load phone cache from disk (cross-process reuse) ──
    with _phone_cache_lock:
        if _phone_cache is None:
            _load_phone_cache_from_disk(api_key, proxy=herosms_proxy, provider=provider, base_url=base_url)

    # ── Helper: request a new phone number ──────────────────
    def _request_new_number():
        global _phone_cache
        client = HeroSMSClient(api_key, proxy=herosms_proxy, provider=provider, base_url=base_url)
        number_info = client.request_number(
            service=service, country=country,
            max_price=max_price if max_price > 0 else None,
        )
        aid = str(number_info.get("activationId", ""))
        raw = str(number_info.get("phoneNumber", ""))
        cpc = str(number_info.get("countryPhoneCode") or number_info.get("countryCode") or "")
        if raw.startswith("+"):
            phone = raw
        elif cpc and raw.startswith(cpc):
            phone = f"+{raw}"
        elif cpc:
            phone = f"+{cpc}{raw}"
        else:
            phone = f"+{raw}"
        _phone_cache = {
            "phone_number": phone, "activation_id": aid,
            "acquired_at": time.time(), "use_count": 0,
            "used_codes": set(), "provider": provider, "client": client,
        }
        logger.info("New %s number: %s activation_id: %s", provider_label, phone, aid)
        _save_phone_cache_to_disk()
        return _phone_cache

    # ── 2. Get phone (cache or new), send to OpenAI ─────────
    # 仅 1 次尝试：拿号成功后用一次。如果是复用号码遇到上限，直接放弃 add-phone
    # （由外层复用循环根据 cache 失活退出，避免悄悄换新号继续注册）。
    with _phone_cache_lock:
        cached = _get_cached_phone()
        if cached:
            phone_number = cached["phone_number"]
            activation_id = cached["activation_id"]
            client = cached["client"]
            is_reuse = True
            print(f"[{provider_label}] 复用号码: {phone_number} (已验证 {cached['use_count']} 次, "
                  f"剩余 {_format_remaining_time(_PHONE_LIFETIME - (time.time() - cached['acquired_at']))})")
        else:
            try:
                info = _request_new_number()
            except Exception as exc:
                logger.error("HeroSMS request_number failed: %s", exc)
                return False
            phone_number = info["phone_number"]
            activation_id = info["activation_id"]
            client = info["client"]
            is_reuse = False
            print(f"[{provider_label}] 获取新号码: {phone_number}")

    # Send phone to OpenAI
    kwargs = {"json": {"phone_number": phone_number}, "headers": headers, "timeout": 30}
    if impersonate:
        kwargs["impersonate"] = impersonate
    try:
        resp = session.post(send_url, **kwargs)
        send_body = ""
        try:
            send_body = resp.text[:500]
        except Exception:
            pass
        print(f"[{provider_label}] add-phone/send -> {resp.status_code} {send_body}")
    except Exception as exc:
        logger.error("add-phone/send request error: %s", exc)
        return False

    if resp.status_code not in (200, 201, 204):
        if _is_phone_limit_error(resp):
            print(f"[{provider_label}] 手机号已达使用上限，失活缓存并放弃本次 add-phone（不会自动换新号）")
            with _phone_cache_lock:
                _invalidate_phone_cache("phone limit reached")
        else:
            logger.error("add-phone/send failed: %s %s", resp.status_code, send_body)
        return False

    # ── 3. Notify HeroSMS & wait for SMS code ───────────────
    try:
        client.set_status(activation_id, 1)
    except Exception:
        pass

    with _phone_cache_lock:
        remaining = _phone_remaining_seconds() if _phone_cache else 180
        used_codes = _phone_cache["used_codes"] if _phone_cache else set()
    wait_timeout = max(60, int(remaining))

    print(f"[{provider_label}] 等待验证码（最多 {wait_timeout} 秒，已用验证码 {len(used_codes)} 个）...")
    code = client.wait_for_code(activation_id, timeout=wait_timeout, poll_interval=3,
                                used_codes=used_codes, openai_resend_fn=openai_resend_fn)
    if not code:
        print(f"[{provider_label}] 超时未收到新验证码")
        with _phone_cache_lock:
            if _phone_cache and _phone_remaining_seconds() <= 0:
                _invalidate_phone_cache("phone lifetime expired during wait")
        return False

    # ── 4. Validate OTP (with retry on 5xx) ─────────────────
    _MAX_VALIDATE_RETRIES = 3
    kwargs_v = {"json": {"code": code}, "headers": headers, "timeout": 30}
    if impersonate:
        kwargs_v["impersonate"] = impersonate

    for retry in range(_MAX_VALIDATE_RETRIES):
        try:
            resp = session.post(validate_url, **kwargs_v)
            resp_text = ""
            try:
                resp_text = resp.text[:500]
            except Exception:
                pass
            print(f"[{provider_label}] phone-otp/validate -> {resp.status_code} {resp_text}")
        except Exception as exc:
            logger.error("phone-otp/validate request error: %s", exc)
            if retry < _MAX_VALIDATE_RETRIES - 1:
                print(f"[{provider_label}] 网络错误，5秒后重试 ({retry+1}/{_MAX_VALIDATE_RETRIES})...")
                time.sleep(5)
                continue
            return False

        if resp.status_code in (200, 201, 204):
            break  # Success!

        if resp.status_code >= 500 and retry < _MAX_VALIDATE_RETRIES - 1:
            wait_secs = 5 * (retry + 1)
            print(f"[{provider_label}] 服务端错误 {resp.status_code}，{wait_secs}秒后重试 ({retry+1}/{_MAX_VALIDATE_RETRIES})...")
            time.sleep(wait_secs)
            continue

        # 4xx or final retry — fail
        logger.error("phone-otp/validate failed: %s %s", resp.status_code, resp_text)
        with _phone_cache_lock:
            if _phone_cache and _phone_cache["activation_id"] == activation_id:
                _phone_cache["used_codes"].add(code)
                _save_phone_cache_to_disk()
        return False
    else:
        return False

    # ── 5. Success! Update cache ────────────────────────────
    print(f"[{provider_label}] 手机验证成功 ✅")
    with _phone_cache_lock:
        if _phone_cache and _phone_cache["activation_id"] == activation_id:
            _phone_cache["use_count"] += 1
            _phone_cache["used_codes"].add(code)
            remaining_secs = _phone_remaining_seconds()
            if remaining_secs > 30:
                print(f"[{provider_label}] 号码 {phone_number} 已验证 {_phone_cache['use_count']} 次，"
                      f"有效期剩余 {_format_remaining_time(remaining_secs)}，建议继续注册以充分利用")
            else:
                print(f"[{provider_label}] 号码 {phone_number} 即将过期，结束激活")
                try:
                    client.set_status(activation_id, 6)
                except Exception:
                    pass
                try:
                    client.finish_activation(activation_id)
                except Exception:
                    pass
                _phone_cache = None
            _save_phone_cache_to_disk()
        else:
            try:
                client.set_status(activation_id, 6)
            except Exception:
                pass
            try:
                client.finish_activation(activation_id)
            except Exception:
                pass
    return True
