from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from email.parser import BytesParser
from email.policy import default
from functools import partial
from PIL import Image
import subprocess
import shutil
import getpass
import json
import uuid
import io
import mimetypes
import warnings
from vc import VC

vc = VC("../images")
vc.build()

print("Notice: Press Ctrl+C to stop.")

# =========================
# CONFIGURATION
# =========================

HOST = "127.0.0.1"
PORT = 8000

NGROK_DOMAIN = "deduct-moocher-gulf.ngrok-free.dev"

BASE_DIR = Path(__file__).resolve().parent
DIRECTORY = BASE_DIR / "dashboard"
UPLOAD_DIR = BASE_DIR / "uploads"

DIRECTORY.mkdir(exist_ok=True)
UPLOAD_DIR.mkdir(exist_ok=True)

MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_PIXELS = 40_000_000

ALLOWED_FORMATS = {
    "PNG": ".png",
    "JPEG": ".jpg",
    "WEBP": ".webp",
    "GIF": ".gif"
}


# =========================
# IMAGE PROCESSING
# =========================

def process_image(image_path):
    result = vc.recognize(image_path, top_k=4)

    return {
        "status": "success",
        "prediction": result["prediction"],
        "similarity": result["similarity"],
        "rejected": result["rejected"],
        "matches": result["matches"]
    }


# =========================
# HTTP HANDLER
# =========================

class Handler(SimpleHTTPRequestHandler):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIRECTORY), **kwargs)

    def send_json(self, data, status=200):

        response = json.dumps(data).encode("utf-8")

        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

        self.wfile.write(response)

    # -------------------------
    # GET REQUESTS
    # -------------------------

    def do_GET(self):

        if self.path.startswith("/uploads/"):

            filename = self.path.split("?", 1)[0].removeprefix("/uploads/")

            if not filename or Path(filename).name != filename:
                self.send_error(403)
                return

            image_path = UPLOAD_DIR / filename

            if not image_path.is_file():
                self.send_error(404)
                return

            mime = mimetypes.guess_type(filename)[0]

            if mime not in ("image/png", "image/jpeg", "image/webp", "image/gif"):
                self.send_error(403)
                return

            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(image_path.stat().st_size))
            self.end_headers()

            with image_path.open("rb") as f:
                shutil.copyfileobj(f, self.wfile)

            return

        if self.path.split("?", 1)[0] == "/":
            self.path = "/index.html"

        super().do_GET()

    # -------------------------
    # POST REQUESTS
    # -------------------------

    def do_POST(self):

        if self.path.split("?", 1)[0] != "/upload":
            self.send_json({"error": "Endpoint not found"}, 404)
            return

        try:

            # Read request size.

            content_length = int(
                self.headers.get("Content-Length", "0")
            )

            if content_length <= 0:
                self.send_json({"error": "Empty upload"}, 400)
                return

            if content_length > MAX_FILE_SIZE + 65536:
                self.send_json({"error": "Upload too large"}, 413)
                return

            # Validate multipart content type.

            content_type = self.headers.get("Content-Type", "")

            if not content_type.lower().startswith("multipart/form-data"):
                self.send_json({
                    "error": "Expected multipart/form-data"
                }, 400)
                return

            # Read request body.

            body = self.rfile.read(content_length)

            if len(body) != content_length:
                self.send_json({"error": "Incomplete upload"}, 400)
                return

            # Parse multipart using Python's standard library.
            # No deprecated cgi module required.

            message = BytesParser(policy=default).parsebytes(
                b"Content-Type: " + content_type.encode("ascii")
                + b"\r\nMIME-Version: 1.0\r\n\r\n"
                + body
            )

            if not message.is_multipart():
                self.send_json({"error": "Invalid multipart data"}, 400)
                return

            uploaded_files = []

            for part in message.iter_parts():

                if part.get_content_disposition() != "form-data":
                    continue

                field_name = part.get_param(
                    "name",
                    header="content-disposition"
                )

                if field_name == "image":
                    uploaded_files.append(part)

            if len(uploaded_files) != 1:
                self.send_json({
                    "error": "Upload exactly one image"
                }, 400)
                return

            part = uploaded_files[0]
            image_data = part.get_payload(decode=True)

            if not image_data:
                self.send_json({"error": "Empty image"}, 400)
                return

            if len(image_data) > MAX_FILE_SIZE:
                self.send_json({"error": "Image exceeds 10 MB"}, 413)
                return

            # Validate image contents.

            try:

                with warnings.catch_warnings():
                    warnings.simplefilter(
                        "error",
                        Image.DecompressionBombWarning
                    )

                    image = Image.open(io.BytesIO(image_data))

                    if image.format not in ALLOWED_FORMATS:
                        self.send_json({
                            "error": "Unsupported image format"
                        }, 400)
                        return

                    if image.width * image.height > MAX_PIXELS:
                        self.send_json({
                            "error": "Image dimensions too large"
                        }, 400)
                        return

                    image.verify()

            except Exception:
                self.send_json({
                    "error": "Invalid or unsafe image"
                }, 400)
                return

            # Generate a safe filename.

            extension = ALLOWED_FORMATS[image.format]
            filename = uuid.uuid4().hex + extension

            image_path = UPLOAD_DIR / filename
            image_path.write_bytes(image_data)

            # PROCESS IMAGE.

            try:
                result = process_image(image_path)

                response = {
                    "success": True,
                    "image": "/uploads/" + filename,
                    "result": result
                }

                self.send_json(response)

            except Exception as e:

                print("Processing error:", repr(e))

                self.send_json({
                    "error": "Image processing failed"
                }, 500)

        except (ValueError, OSError, UnicodeError) as e:

            print("Request error:", repr(e))

            self.send_json({
                "error": "Invalid request"
            }, 400)


# =========================
# START SERVER
# =========================

server = ThreadingHTTPServer(
    (HOST, PORT),
    Handler
)

server.daemon_threads = True

tunnel = None

try:

    ngrok = shutil.which("ngrok")

    if not ngrok:
        raise FileNotFoundError("ngrok is not installed")

    check = subprocess.run(
        [ngrok, "config", "check"],
        capture_output=True,
        text=True
    )

    if check.returncode != 0:

        print("\n! ngrok authentication required !")

        token = getpass.getpass(
            "Enter your ngrok authtoken: "
        ).strip()

        if not token:
            raise ValueError("No token provided")

        subprocess.run(
            [ngrok, "config", "add-authtoken", token],
            check=True
        )

    tunnel = subprocess.Popen([
        ngrok,
        "http",
        f"--url=https://{NGROK_DOMAIN}",
        str(PORT)
    ])

    print(f"Public URL: https://{NGROK_DOMAIN}")

except (
    FileNotFoundError,
    ValueError,
    subprocess.CalledProcessError,
    OSError
) as e:

    print(f"\n!!! Tunnel error: {e} !!!")
    print("Running without ngrok.")

print(f"Server running at http://{HOST}:{PORT}")

try:

    server.serve_forever()

except KeyboardInterrupt:

    print("\nHalting...")

finally:

    server.server_close()

    if tunnel and tunnel.poll() is None:

        tunnel.terminate()

        try:
            tunnel.wait(timeout=5)

        except subprocess.TimeoutExpired:
            tunnel.kill()
            tunnel.wait()

    print("Halted.")