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
API_KEY_ENV = "GAMESKINBO_API_KEY"
SUPPORTED_REGIONS = {"BD", "IND", "BR", "US", "SAC", "NA", "ID", "SG", "PK"}


def provider_request(path, params=None):
    api_key = os.environ.get(API_KEY_ENV, "").strip()
    if not api_key:
        return None, "API key is not configured on the server.", 503

    url = PROVIDER_URL + path
    if params:
        url += "?" + urlencode(params)

    req = Request(url, headers={
        "x-api-key": api_key,
        "Accept": "application/json",
        "User-Agent": "FreeFireUIDChecker/1.2"
    })

    try:
        with urlopen(req, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
            return payload, None, 200
    except HTTPError as error:
        try:
            details = json.loads(error.read().decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            details = {}
        message = details.get("error") or details.get("message") or "The player data provider rejected the request."
        status = 404 if error.code == 404 else (429 if error.code == 429 else 502)
        return details, message, status
    except (URLError, TimeoutError):
        return None, "The player data provider is temporarily unreachable.", 502
    except (ValueError, UnicodeDecodeError):
        return None, "The player data provider returned an invalid response.", 502


@app.route("/", methods=["GET"])
def home():
    return jsonify({
        "name": "FREE FIRE UID CHECKER API",
        "version": "1.2.0",
        "status": "online",
        "provider": "Games Kinbo",
        "message": "API server is running"
    })


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "healthy"})


@app.route("/api/provider-status", methods=["GET"])
def provider_status():
    configured = bool(os.environ.get(API_KEY_ENV, "").strip())
    return jsonify({
        "provider": "Games Kinbo",
        "configured": configured,
        "region_default": "BD",
        "message": "Provider key configured." if configured else "Set GAMESKINBO_API_KEY in Render environment variables."
    })


@app.route("/api/info", methods=["GET"])
def info():
    uid = request.args.get("uid", "").strip()
    region = request.args.get("region", "BD").strip().upper()

    if not re.fullmatch(r"\d{5,15}", uid):
        return jsonify({
            "success": False,
            "message": "Please enter a valid UID containing 5 to 15 digits."
        }), 400

    if region not in SUPPORTED_REGIONS:
        return jsonify({
            "success": False,
            "uid": uid,
            "message": "Unsupported region. Supported regions: BD, IND, BR, US, SAC, NA, ID, SG, PK."
        }), 400

    payload, error, status = provider_request("/ff-info/get", {"uid": uid, "region": region})
    if error:
        return jsonify({
            "success": False,
            "uid": uid,
            "region": region,
            "message": error,
            "provider_response": payload
        }), status

    return jsonify({
        "success": True,
        "uid": uid,
        "region": region,
        "data": payload
    }), 200


@app.route("/api/usage", methods=["GET"])
def usage():
    payload, error, status = provider_request("/api/usage")
    if error:
        return jsonify({
            "success": False,
            "message": error,
            "provider_response": payload
        }), status
    return jsonify({"success": True, "usage": payload}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")))
