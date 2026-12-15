import requests
import sys
import json
URL = "https://deduct-moocher-gulf.ngrok-free.dev/upload"
# URL = "http://127.0.0.1:8000/upload"
IMAGE_PATH = "../anthracnose_countertest.jpg"
try:
    with open(IMAGE_PATH, "rb") as image:
        response = requests.post(
            URL,
            files={
                "image": (
                    "test.png",
                    image,
                    "image/png"
                )
            },
            timeout=60
        )
    print("HTTP Status:", response.status_code)
    print("Response:")
    try:
        print(json.dumps(response.json(), indent=4))
    except ValueError:
        print(response.text)
except requests.exceptions.RequestException as e:
    print("Request failed:", e)
except FileNotFoundError:
    print("Image not found:", IMAGE_PATH)