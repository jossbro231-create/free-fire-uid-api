import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from flask import Flask, jsonify, request
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

PROVIDER_URL = "https://freefireinfo-zy9l.onrender.com"
PROVIDER_NAME = "PRINCE-LKTEAM Free Fire API"
SUPPORTED_REGIONS = {
    "IND", "SG", "RU", "ID", "TW", "US", "VN", "TH",
    "ME", "PK", "CIS", "BR", "BD"
}


def provider_request(endpoint, params):
    url = PROVIDER_URL + endpoint + "?" + urlencode(params)
    req = Request(url, headers={
        "Accept": "application/json",
        "User-Agent": "FreeFireUIDChecker/2.0"
    })

    try:
        with urlopen(req, timeout=25) as response:
            body = response.read().decode("utf-8")
            return json.loads(body), None, 200
    except HTTPError as error:
        try:
            details = json.loads(error.read().decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            details = {"message": "Provider returned a non-JSON error."}
        status = error.code if error.code in (400, 404, 429) else 502
        message = details.get("message") or details.get("error") or "Player data provider error."
        return details, message, status
    except (URLError, TimeoutError):
        return None, "Player data provider is temporarily unreachable.", 502
    except (ValueError, UnicodeDecodeError):
        return None, "Player data provider returned invalid JSON.", 502


def validate_uid(uid):
    return bool(re.fullmatch(r"\d{5,15}", uid or ""))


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


@app.route("/", methods=["GET"])
def home():
    return jsonify({
        "name": "FREE FIRE UID CHECKER API",
        "version": "2.0.0",
        "status": "online",
        "provider": PROVIDER_NAME,
        "message": "API server is running"
    })


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "healthy"})


@app.route("/api/provider-status", methods=["GET"])
def provider_status():
    return jsonify({
        "provider": PROVIDER_NAME,
        "configured": True,
        "authentication_required": False,
        "supported_regions": sorted(SUPPORTED_REGIONS),
        "recommended_limit": "60 requests per minute per IP",
        "message": "Public provider configured. Live availability depends on the upstream service."
    })


@app.route("/api/info", methods=["GET"])
def info():
    uid = request.args.get("uid", "").strip()
    region = request.args.get("region", "BD").strip().upper()

    if not validate_uid(uid):
        return error_response(uid, region, "Enter a valid UID containing 5 to 15 digits.", 400)
    if region not in SUPPORTED_REGIONS:
        return error_response(uid, region, "Unsupported region code.", 400)

    payload, error, status = provider_request(
        "/api/v1/player-profile",
        {"uid": uid, "server": region}
    )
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
    uid = request.args.get("uid", "").strip()
    region = request.args.get("region", "BD").strip().upper()
    gamemode = request.args.get("gamemode", "br").strip().lower()
    matchmode = request.args.get("matchmode", "CAREER").strip().upper()

    if not validate_uid(uid):
        return error_response(uid, region, "Enter a valid UID containing 5 to 15 digits.", 400)
    if region not in SUPPORTED_REGIONS:
        return error_response(uid, region, "Unsupported region code.", 400)
    if gamemode not in ("br", "cs"):
        return error_response(uid, region, "gamemode must be br or cs.", 400)
    if matchmode not in ("CAREER", "NORMAL", "RANKED"):
        return error_response(uid, region, "matchmode must be CAREER, NORMAL, or RANKED.", 400)

    payload, error, status = provider_request(
        "/api/v1/player-stats",
        {
            "uid": uid,
            "server": region,
            "gamemode": gamemode,
            "matchmode": matchmode
        }
    )
    if error:
        return error_response(uid, region, error, status, payload)

    return jsonify({
        "success": True,
        "uid": uid,
        "region": region,
        "data": payload
    })


@app.route("/api/search", methods=["GET"])
def search():
    keyword = request.args.get("keyword", "").strip()
    region = request.args.get("region", "BD").strip().upper()

    if not keyword or len(keyword) > 40:
        return jsonify({"success": False, "message": "Enter a search keyword (maximum 40 characters)."}), 400
    if region not in SUPPORTED_REGIONS:
        return error_response("", region, "Unsupported region code.", 400)

    payload, error, status = provider_request(
        "/api/v1/search-players",
        {"keyword": keyword, "server": region}
    )
    if error:
        return error_response("", region, error, status, payload)

    return jsonify({"success": True, "region": region, "data": payload})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(__import__("os").environ.get("PORT", "5000")))
