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

PROVIDER_URL = "https://api.gameskinbo.com"
PROVIDER_NAME = "GamesKinbo Free Fire Info API"
SUPPORTED_REGIONS = {
    "BD", "IND", "BR", "US", "SAC", "NA", "TH", "ID", "SG", "PK"
}


def provider_request(path, params=None):
    api_key = os.environ.get("GAMESKINBO_API_KEY", "").strip()
    if not api_key:
        return None, "GamesKinbo API key is not configured on the server.", 503

    query = "?" + urlencode(params) if params else ""
    req = Request(
        PROVIDER_URL + path + query,
        headers={
            "Accept": "application/json",
            "x-api-key": api_key,
            "User-Agent": "FreeFireUIDChecker/3.0"
        }
    )

    try:
        with urlopen(req, timeout=30) as response:
            body = response.read().decode("utf-8")
            return json.loads(body), None, 200
    except HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        try:
            details = json.loads(raw)
        except ValueError:
            details = {"message": raw[:500] or "Provider returned a non-JSON error."}
        if error.code == 401:
            message = "GamesKinbo rejected the API key. Check or replace the key."
        elif error.code == 429:
            message = details.get("error") or "GamesKinbo request limit reached."
        elif error.code == 402:
            message = details.get("error") or "Invalid UID or provider-side lookup error."
        else:
            message = details.get("error") or details.get("message") or "GamesKinbo provider error."
        status = 429 if error.code == 429 else (400 if error.code == 402 else (401 if error.code == 401 else 502))
        return details, message, status
    except (URLError, TimeoutError):
        return None, "GamesKinbo provider is temporarily unreachable.", 502
    except (ValueError, UnicodeDecodeError):
        return None, "GamesKinbo returned invalid JSON.", 502


def validate_uid(uid):
    return bool(re.fullmatch(r"\\d{5,15}", uid or ""))


def error_response(uid, region, message, status, provider_response=None):
    result = {
        "success": False,
        "uid": uid,
        "region": region,
        "message": message
    }
    if provider_response is not None:
        result["provider_response"] = provider_response
    return jsonify(result), status


def get_player(uid, region):
    return provider_request("/ff-info/get", {"uid": uid, "region": region})


@app.route("/", methods=["GET"])
def home():
    return jsonify({
        "name": "FREE FIRE UID CHECKER API",
        "version": "3.0.0",
        "status": "online",
        "provider": PROVIDER_NAME,
        "message": "API server is running"
    })


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "healthy"})


@app.route("/api/provider-status", methods=["GET"])
def provider_status():
    configured = bool(os.environ.get("GAMESKINBO_API_KEY", "").strip())
    return jsonify({
        "provider": PROVIDER_NAME,
        "configured": configured,
        "authentication_required": True,
        "supported_regions": sorted(SUPPORTED_REGIONS),
        "free_plan_limit": "50 API calls per month",
        "free_plan_rate_limit": "5 requests per minute",
        "message": "API key configured." if configured else "Add GAMESKINBO_API_KEY in Render environment variables."
    })


@app.route("/api/info", methods=["GET"])
def info():
    uid = request.args.get("uid", "").strip()
    region = request.args.get("region", "BD").strip().upper()

    if not validate_uid(uid):
        return error_response(uid, region, "Enter a valid UID containing 5 to 15 digits.", 400)
    if region not in SUPPORTED_REGIONS:
        return error_response(uid, region, "Unsupported region code.", 400)

    payload, error, status = get_player(uid, region)
    if error:
        return error_response(uid, region, error, status, payload)

    return jsonify({
        "success": True,
        "uid": uid,
        "region": region,
        "data": payload
    })


@app.route("/api/profile", methods=["GET"])
def profile():
    return info()


@app.route("/api/stats", methods=["GET"])
def stats():
    # GamesKinbo's documented player endpoint returns profile and stats together.
    uid = request.args.get("uid", "").strip()
    region = request.args.get("region", "BD").strip().upper()

    if not validate_uid(uid):
        return error_response(uid, region, "Enter a valid UID containing 5 to 15 digits.", 400)
    if region not in SUPPORTED_REGIONS:
        return error_response(uid, region, "Unsupported region code.", 400)

    payload, error, status = get_player(uid, region)
    if error:
        return error_response(uid, region, error, status, payload)

    return jsonify({
        "success": True,
        "uid": uid,
        "region": region,
        "data": payload,
        "note": "GamesKinbo returns profile and statistics in the same response."
    })


@app.route("/api/usage", methods=["GET"])
def usage():
    payload, error, status = provider_request("/api/usage")
    if error:
        return error_response("", "", error, status, payload)
    return jsonify({"success": True, "data": payload})


@app.route("/api/search", methods=["GET"])
def search():
    return jsonify({
        "success": False,
        "message": "GamesKinbo documentation does not currently list a player-search endpoint. Use /api/info with a UID."
    }), 501


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")))
