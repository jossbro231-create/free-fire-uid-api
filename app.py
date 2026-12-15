import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from flask import Flask, jsonify, request
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

GAMESKINBO_URL = "https://api.gameskinbo.com"
GAMESKINBO_NAME = "GamesKinbo"
SUPPORTED_REGIONS = {
    "BD", "IND", "BR", "US", "SAC", "NA", "TH", "ID", "SG", "PK",
    "RU", "VN", "TW", "ME", "CIS"
}
FAILOVER_HTTP_CODES = {401, 403, 429, 500, 502, 503, 504}


def decode_body(raw):
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return {"message": (raw or "Provider returned an empty response.")[:500]}


def should_failover(status, payload):
    if status in FAILOVER_HTTP_CODES:
        return True
    if status == 402:
        # Some providers use 402 for either an invalid UID or a temporary upstream failure.
        # Only skip failover when the response clearly says the player does not exist.
        message = json.dumps(payload, ensure_ascii=False).lower()
        definitive_missing_player = any(word in message for word in (
            "player not found", "uid not found", "no player exists", "account does not exist"
        ))
        return not definitive_missing_player
    if status == 404:
        message = json.dumps(payload, ensure_ascii=False).lower()
        return not any(word in message for word in ("player not found", "uid not found", "no player"))
    return False


def request_json(url, headers):
    req = Request(url, headers=headers)
    try:
        with urlopen(req, timeout=25) as response:
            return decode_body(response.read().decode("utf-8")), None, response.status
    except HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        return decode_body(raw), str(error.code), error.code
    except (URLError, TimeoutError, OSError) as error:
        return {"message": str(error)[:300]}, "network_error", 503
    except (UnicodeDecodeError, ValueError) as error:
        return {"message": str(error)[:300]}, "invalid_response", 502


def load_gameskinbo_keys():
    # Keep the original variable for backward compatibility, then load any
    # numbered keys added later (GAMESKINBO_API_KEY_1, _2, _3, ...).
    keys = []
    legacy = os.environ.get("GAMESKINBO_API_KEY", "").strip()
    if legacy:
        keys.append(legacy)

    numbered = []
    for env_name, value in os.environ.items():
        match = re.fullmatch(r"GAMESKINBO_API_KEY_(\\d+)", env_name)
        if match and value.strip():
            numbered.append((int(match.group(1)), value.strip()))

    for _, value in sorted(numbered, key=lambda item: item[0]):
        if value not in keys:
            keys.append(value)
    return keys


def gameskinbo_lookup(uid, region):
    keys = load_gameskinbo_keys()
    if not keys:
        return None, {"message": "GamesKinbo API key is not configured."}, 503

    query = urlencode({"uid": uid, "region": region})
    last_payload = {"message": "No usable GamesKinbo API key."}
    last_status = 503

    for key in keys:
        payload, error, status = request_json(
            GAMESKINBO_URL + "/ff-info/get?" + query,
            {
                "Accept": "application/json",
                "x-api-key": key,
                "User-Agent": "FreeFireUIDChecker/3.3"
            }
        )
        last_payload, last_status = payload, status

        # Move to another configured key only when this key is rejected.
        # A 429 quota/rate-limit response must not be bypassed by key rotation.
        if status in (401, 403):
            continue

        return (payload if error is None else None), payload, status

    return None, last_payload, last_status


def freefirecommunity_lookup(uid, region):
    key = os.environ.get("BACKUP_API_KEY_2", "").strip()
    if not key:
        return None, {"message": "Backup provider 1 API key is not configured."}, 503

    # Free Fire Community groups Bangladesh under the Singapore (sg) region.
    region_map = {
        "BD": "sg", "SG": "sg", "ID": "sg", "ME": "sg", "VN": "sg",
        "TH": "sg", "CIS": "sg", "RU": "sg", "TW": "sg", "PK": "sg",
        "IND": "ind",
        "BR": "br", "US": "br", "NA": "br", "SAC": "br"
    }
    provider_region = region_map.get(region)
    if not provider_region:
        return None, {"message": "Region is not supported by Backup provider 1."}, 400

    query = urlencode({"region": provider_region, "uid": uid})
    payload, error, status = request_json(
        "https://developers.freefirecommunity.com/api/v1/info?" + query,
        {
            "Accept": "application/json",
            "x-api-key": key,
            "User-Agent": "FreeFireUIDChecker/3.2 (+https://free-fire-uid-api.onrender.com)"
        }
    )
    if error is not None:
        return None, payload, status
    if not isinstance(payload, dict) or not isinstance(payload.get("basicInfo"), dict):
        return None, payload if isinstance(payload, dict) else {"message": "Invalid provider response."}, 502
    return payload, payload, status


def upbot_lookup(uid, region):
    key = os.environ.get("BACKUP_API_KEY_3", "").strip()
    if not key:
        return None, {"message": "Backup provider 2 API key is not configured."}, 503

    query = urlencode({"uid": uid, "region": region})
    payload, error, status = request_json(
        "https://api.upbot.top/getinfo?" + query,
        {
            "Accept": "application/json",
            "Authorization": "Bearer " + key,
            "User-Agent": "FreeFireUIDChecker/3.2"
        }
    )
    if error is not None:
        return None, payload, status
    if not isinstance(payload, dict) or str(payload.get("status", "")).lower() != "success":
        return None, payload if isinstance(payload, dict) else {"message": "Invalid provider response."}, 502
    return payload, payload, status


def load_fallback_providers():
    raw = os.environ.get("FALLBACK_PROVIDERS_JSON", "[]")
    try:
        items = json.loads(raw)
        return items if isinstance(items, list) else []
    except (ValueError, TypeError):
        return []


def generic_provider_lookup(provider, uid, region):
    name = str(provider.get("name") or "Fallback provider")
    base_url = str(provider.get("base_url") or "").rstrip("/")
    path = str(provider.get("path") or "")
    key_env = str(provider.get("key_env") or "")
    key = os.environ.get(key_env, "").strip() if key_env else ""
    if not base_url or not path.startswith("/"):
        return None, {"message": name + " has incomplete URL/path configuration."}, 503
    if key_env and not key:
        return None, {"message": name + " API key is not configured."}, 503

    uid_param = str(provider.get("uid_param") or "uid")
    region_param = str(provider.get("region_param") or "region")
    params = {uid_param: uid}
    if region_param:
        params[region_param] = region
    extra_params = provider.get("extra_params") or {}
    if isinstance(extra_params, dict):
        params.update({str(k): str(v) for k, v in extra_params.items()})
    headers = {"Accept": "application/json", "User-Agent": "FreeFireUIDChecker/3.1"}
    auth_header = str(provider.get("auth_header") or "x-api-key")
    auth_prefix = str(provider.get("auth_prefix") or "")
    if key:
        headers[auth_header] = auth_prefix + key
    payload, error, status = request_json(base_url + path + "?" + urlencode(params), headers)
    return (payload if error is None else None), payload, status


def get_player(uid, region):
    attempts = []
    providers = [{
        "name": GAMESKINBO_NAME,
        "lookup": lambda: gameskinbo_lookup(uid, region)
    }, {
        "name": "Backup Provider 1",
        "lookup": lambda: freefirecommunity_lookup(uid, region)
    }, {
        "name": "Backup Provider 2",
        "lookup": lambda: upbot_lookup(uid, region)
    }]
    for item in load_fallback_providers():
        if isinstance(item, dict) and item.get("enabled", True):
            providers.append({
                "name": str(item.get("name") or "Fallback provider"),
                "lookup": lambda item=item: generic_provider_lookup(item, uid, region)
            })

    for provider in providers:
        name = provider["name"]
        data, details, status = provider["lookup"]()
        if data is not None:
            return data, name, attempts
        attempts.append({
            "provider": name,
            "status": status,
            "message": details.get("message") or details.get("error") or "Provider request failed."
        })
        if not should_failover(status, details):
            return None, None, attempts

    return None, None, attempts


def valid_uid(uid):
    return bool(re.fullmatch(r"\d{5,15}", uid or ""))


def error_response(uid, region, message, attempts=None, status=502):
    result = {"success": False, "uid": uid, "region": region, "message": message}
    return jsonify(result), status


@app.route("/", methods=["GET"])
def home():
    return jsonify({
        "name": "FREE FIRE UID CHECKER API",
        "version": "3.1.0",
        "status": "online",
        "provider": "Automatic API Failover",
        "message": "API server is running"
    })


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "healthy"})


@app.route("/api/provider-status", methods=["GET"])
def provider_status():
    admin_token = os.environ.get("ADMIN_STATUS_TOKEN", "").strip()
    supplied_token = request.headers.get("X-Admin-Token", "").strip()
    if not admin_token or supplied_token != admin_token:
        return jsonify({"success": False, "message": "Not found."}), 404

    fallbacks = load_fallback_providers()
    providers = [{
        "name": GAMESKINBO_NAME,
        "enabled": True,
        "configured": bool(os.environ.get("GAMESKINBO_API_KEY", "").strip()),
        "priority": 1
    }, {
        "name": "Backup Provider 1",
        "enabled": True,
        "configured": bool(os.environ.get("BACKUP_API_KEY_2", "").strip()),
        "priority": 2
    }, {
        "name": "Backup Provider 2",
        "enabled": True,
        "configured": bool(os.environ.get("BACKUP_API_KEY_3", "").strip()),
        "priority": 3
    }]
    for index, item in enumerate(fallbacks, start=4):
        if not isinstance(item, dict):
            continue
        key_env = str(item.get("key_env") or "")
        providers.append({
            "name": str(item.get("name") or "Fallback provider"),
            "enabled": bool(item.get("enabled", True)),
            "configured": bool(item.get("base_url") and item.get("path") and (not key_env or os.environ.get(key_env, "").strip())),
            "priority": index
        })
    return jsonify({
        "success": True,
        "mode": "automatic_failover",
        "switch_on": ["expired/unauthorized key", "rate limit", "provider server errors", "network failure", "provider route failure"],
        "providers": providers
    })


@app.route("/api/info", methods=["GET"])
def info():
    uid = request.args.get("uid", "").strip()
    region = request.args.get("region", "BD").strip().upper()
    if not valid_uid(uid):
        return error_response(uid, region, "UID must contain 5 to 15 digits.", status=400)
    if region not in SUPPORTED_REGIONS:
        return error_response(uid, region, "Unsupported region code.", status=400)

    data, provider, attempts = get_player(uid, region)
    if data is None:
        return error_response(uid, region, "All configured providers failed or are unavailable.", attempts)
    return jsonify({
        "success": True,
        "uid": uid,
        "region": region,
        "data": data
    })


@app.route("/api/profile", methods=["GET"])
def profile():
    return info()


@app.route("/api/stats", methods=["GET"])
def stats():
    return info()


@app.route("/api/search", methods=["GET"])
def search():
    return jsonify({
        "success": False,
        "message": "Player search is not enabled. Use /api/info with a UID."
    }), 501


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")))
