import os
import time
import requests
from dotenv import load_dotenv, find_dotenv

load_dotenv(find_dotenv())

LOG_URL = "http://4.224.186.213/evaluation-service/logs"
AUTH_URL = "http://4.224.186.213/evaluation-service/auth"

cached_token = ""
token_expiry = 0


def get_token():
    global cached_token, token_expiry

    if cached_token and time.time() < token_expiry - 60:
        return cached_token

    try:
        body = {
            "email": os.getenv("AFFORDMED_EMAIL", ""),
            "name": os.getenv("AFFORDMED_NAME", ""),
            "rollNo": os.getenv("AFFORDMED_ROLL", ""),
            "accessCode": os.getenv("AFFORDMED_ACCESS_CODE", ""),
            "clientID": os.getenv("AFFORDMED_CLIENT_ID", ""),
            "clientSecret": os.getenv("AFFORDMED_CLIENT_SECRET", ""),
        }
        resp = requests.post(AUTH_URL, json=body, timeout=10)
        result = resp.json()
        cached_token = result.get("access_token", "")
        token_expiry = result.get("expires_in", 0)
    except Exception:
        pass

    return cached_token


def Log(stack, level, package, message):
    token = get_token()
    if not token:
        return

    body = {
        "stack": stack,
        "level": level,
        "package": package,
        "message": message
    }

    try:
        requests.post(
            LOG_URL,
            json=body,
            headers={"Authorization": f"Bearer {token}"},
            timeout=5
        )
    except Exception:
        pass
