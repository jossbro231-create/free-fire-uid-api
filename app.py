
from flask import Flask, jsonify, request
from flask_cors import CORS
import re

app = Flask(__name__)
CORS(app)

@app.route("/", methods=["GET"])
def home():
    return jsonify({
        "name": "FREE FIRE UID CHECKER API",
        "version": "1.0.0",
        "status": "online",
        "expiry": "Never",
        "message": "API server is running"
    })

@app.route("/api/info", methods=["GET"])
def info():
    uid = request.args.get("uid", "")

    if not re.fullmatch(r"\d{5,15}", uid):
        return jsonify({
            "success": False,
            "message": "Please enter a valid UID"
        }), 400

    return jsonify({
        "success": False,
        "uid": uid,
        "message": "Player data provider is not connected yet"
    }), 503

@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "healthy"
    })

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
