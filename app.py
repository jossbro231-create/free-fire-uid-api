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

PROVIDER_URL = "https://api.gameskinbo.com/ff-info/get"
API_KEY_ENV = "GAMESKINBO_API_KEY"
ALLOWED_REGIONS = {"BD", "IND", "BR", "US", "SAC", "NA", "TH", "ID", "SG", "PK"}


@app.route("/", methods=["GET"])
def home():
    return jsonify({
        "name": "FREE FIRE UID CHECKER API",
        "version": "1.1.0",
        "status": "online",
        "message": "API server is running"
    })


@app.route("/api/provider-status", methods=["GET"])
def provider_status():
    return jsonify({
        "provider": "Games Kinbo",
        "configured": bool(os.environ.get(API_KEY_ENV)),
        "region_default": "BD",
        "message": (
            "Provider key is configured."
            if os.environ.get(API_KEY_ENV)
            else "Provider API key is not configured on the server."
        )
    })


@app.route("/api/info", methods=["GET"])
def info():
    uid = request.args.get("uid", "").strip()
    region = request.args.get("region", "BD").strip().upper()

    if not re.fullmatch(r"\d{5,15}", uid):
        return jsonify({
            "success": False,
            "message": "Please enter a valid UID (5 to 15 digits)."
        }), 400

    if region not in ALLOWED_REGIONS:
        return jsonify({
            "success": False,
            "uid": uid,
            "message": "Unsupported region. Try BD, IND, BR, US, TH, ID, SG or PK."
        }), 400

    api_key = os.environ.get(API_KEY_ENV, "").strip()
    if not api_key:
        return jsonify({
            "success": False,
            "uid": uid,
            "message": "The player data provider is not configured. Add GAMESKINBO_API_KEY to the server environment."
        }), 503

    url = PROVIDER_URL + "?" + urlencode({"uid": uid, "region": region})
    req = Request(url, headers={
        "x-api-key": api_key,
        "Accept": "application/json",
        "User-Agent": "FreeFireUIDChecker/1.1"
    })

    try:
        with urlopen(req, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return jsonify({
            "success": True,
            "uid": uid,
            "region": region,
            "data": payload
        }), 200
    except HTTPError as error:
        try:
            details = json.loads(error.read().decode("utf-8"))
        except Exception:
            details = {}
        message = details.get("error") or details.get("message") or "Player data provider rejected the request."
        status = 404 if error.code == 404 else 502
        return jsonify({
            "success": False,
            "uid": uid,
            "region": region,
            "message": message,
            "provider_status": error.code
        }), status
    except (URLError, TimeoutError):
        return jsonify({
            "success": False,
            "uid": uid,
            "region": region,
            "message": "Player data provider is temporarily unreachable. Please try again later."
        }), 502
    except (ValueError, UnicodeDecodeError):
        return jsonify({
            "success": False,
            "uid": uid,
            "region": region,
            "message": "Player data provider returned an invalid response."
        }), 502


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "healthy"})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")))
