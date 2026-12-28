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
import os
import mimetypes
import warnings
import queue
import threading
import time
from vc import VC
rootdir = Path.home()  / "Projects" / "mohinh-khtn"
os.chdir(rootdir) 
vc = VC("images")
vc.build()

print("Notice: Press Ctrl+C to stop; may need to press twice.")

# =========================
# CONFIGURATION
# =========================

HOST = "127.0.0.1"
PORT = 8000

NGROK_DOMAIN = "deduct-moocher-gulf.ngrok-free.dev"

BASE_DIR = Path(__file__).resolve().parent
POLICY_FILE = BASE_DIR / "policy.yml"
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
capture_pending = False
capture_lock = threading.Lock()
# =========================
# REAL-TIME DASHBOARD
# =========================

subscribers = []
subscribers_lock = threading.Lock()

latest_update = None

# =========================
# CAMERA REMOTE CONTROL
# =========================

capture_pending = False
capture_lock = threading.Lock()

CAMERA_POLL_INTERVAL = 2
CAMERA_CAPTURE_INTERVAL = 86400

def publish_update(data):
    global latest_update

    with subscribers_lock:
        latest_update = data

        for subscriber in subscribers:
            try:
                subscriber.put_nowait(data)
            except queue.Full:
                pass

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

    # ========================================
    # INITIALIZATION
    # ========================================

    def __init__(self, *args, **kwargs):
        super().__init__(
            *args,
            directory=str(DIRECTORY),
            **kwargs
        )


    # ========================================
    # JSON RESPONSE
    # ========================================

    def send_json(self, data, status=200):

        response = json.dumps(data).encode("utf-8")

        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

        self.wfile.write(response)


    # ========================================
    # REAL-TIME SERVER-SENT EVENTS
    # ========================================

    def send_events(self):

        client_queue = queue.Queue(maxsize=20)

        with subscribers_lock:
            subscribers.append(client_queue)
            initial_data = latest_update

        self.send_response(200)
        self.send_header(
            "Content-Type",
            "text/event-stream"
        )
        self.send_header(
            "Cache-Control",
            "no-cache"
        )
        self.send_header(
            "Connection",
            "keep-alive"
        )
        self.send_header(
            "X-Accel-Buffering",
            "no"
        )
        self.end_headers()

        try:

            # Send the latest result immediately
            if initial_data is not None:

                message = (
                    f"data: {json.dumps(initial_data)}\n\n"
                )

                self.wfile.write(message.encode("utf-8"))
                self.wfile.flush()


            # Listen for new updates
            while True:

                try:

                    data = client_queue.get(timeout=15)

                    message = (
                        f"data: {json.dumps(data)}\n\n"
                    )

                    self.wfile.write(message.encode("utf-8"))
                    self.wfile.flush()


                # Keep connection alive
                except queue.Empty:

                    self.wfile.write(b": heartbeat\n\n")
                    self.wfile.flush()


        except (
            BrokenPipeError,
            ConnectionResetError,
            OSError
        ):
            pass


        finally:

            with subscribers_lock:

                if client_queue in subscribers:
                    subscribers.remove(client_queue)


    # ========================================
    # GET REQUESTS
    # ========================================

    def do_GET(self):

        path = self.path.split("?", 1)[0]
        global capture_pending
        if self.path == "/api/camera/command":
            with capture_lock:
                should_capture = capture_pending
                capture_pending = False

            response = {
                "capture": should_capture
            }

            body = json.dumps(response).encode("utf-8")

            if should_capture:
                print("[ESP32] Capture command delivered!")

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return

        # ESP32 CAMERA COMMAND POLLING
        if path == "/api/camera/command":

            with capture_lock:
                should_capture = capture_pending
                capture_pending = False

            if should_capture:
                print("[ESP32] Capture command delivered!")

            self.send_json({
                "capture": should_capture
            })

            return
        # REAL-TIME EVENTS
        if path == "/events":

            self.send_events()
            return


        # IMAGE ACCESS
        if path.startswith("/uploads/"):

            filename = path.removeprefix("/uploads/")

            if not filename or Path(filename).name != filename:

                self.send_error(403)
                return


            image_path = UPLOAD_DIR / filename

            if not image_path.is_file():

                self.send_error(404)
                return


            mime = mimetypes.guess_type(filename)[0]

            if mime not in (
                "image/png",
                "image/jpeg",
                "image/webp",
                "image/gif"
            ):

                self.send_error(403)
                return


            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Length",
                str(image_path.stat().st_size)
            )
            self.end_headers()


            with image_path.open("rb") as f:

                shutil.copyfileobj(f, self.wfile)

            return


        # DEFAULT DASHBOARD PAGE
        if path == "/":

            self.path = "/index.html"


        super().do_GET()


    # ========================================
    # POST REQUESTS
    # ========================================

    def do_POST(self):

        path = self.path.split("?", 1)[0]
        global capture_pending

        if self.path == "/api/camera/capture":
            with capture_lock:
                capture_pending = True

            print("\n========== CAMERA COMMAND ==========")
            print("Dashboard requested a capture!")
            print("Capture pending: True")
            print("===================================\n")

            response = {
                "success": True,
                "message": "Capture command queued"
            }

            body = json.dumps(response).encode("utf-8")

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return

        self.send_error(404, "Not Found")
        # REQUEST CAMERA CAPTURE
        if path == "/api/camera/capture":

            with capture_lock:
                capture_pending = True

            self.send_json({
                "success": True,
                "message": "Capture command queued"
            })

            return
        if path != "/upload":

            self.send_json(
                {"error": "Endpoint not found"},
                404
            )
            return


        try:

            # READ REQUEST SIZE
            content_length = int(
                self.headers.get("Content-Length", "0")
            )

            if content_length <= 0:

                self.send_json(
                    {"error": "Empty upload"},
                    400
                )
                return


            if content_length > MAX_FILE_SIZE + 65536:

                self.send_json(
                    {"error": "Upload too large"},
                    413
                )
                return


            # VALIDATE MULTIPART CONTENT
            content_type = self.headers.get("Content-Type", "")

            if not content_type.lower().startswith("multipart/form-data"):

                self.send_json(
                    {"error": "Expected multipart/form-data"},
                    400
                )
                return


            # READ REQUEST BODY
            body = self.rfile.read(content_length)

            if len(body) != content_length:

                self.send_json(
                    {"error": "Incomplete upload"},
                    400
                )
                return


            # PARSE MULTIPART DATA
            message = BytesParser(policy=default).parsebytes(

                b"Content-Type: "
                + content_type.encode("ascii")

                + b"\r\nMIME-Version: 1.0\r\n\r\n"

                + body
            )


            if not message.is_multipart():

                self.send_json(
                    {"error": "Invalid multipart data"},
                    400
                )
                return


            # FIND UPLOADED IMAGE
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

                self.send_json(
                    {"error": "Upload exactly one image"},
                    400
                )
                return


            part = uploaded_files[0]
            image_data = part.get_payload(decode=True)


            if not image_data:

                self.send_json(
                    {"error": "Empty image"},
                    400
                )
                return


            if len(image_data) > MAX_FILE_SIZE:

                self.send_json(
                    {"error": "Image exceeds 10 MB"},
                    413
                )
                return


            # VALIDATE IMAGE
            try:

                with warnings.catch_warnings():

                    warnings.simplefilter(
                        "error",
                        Image.DecompressionBombWarning
                    )

                    image = Image.open(io.BytesIO(image_data))

                    if image.format not in ALLOWED_FORMATS:

                        self.send_json(
                            {"error": "Unsupported image format"},
                            400
                        )
                        return


                    if image.width * image.height > MAX_PIXELS:

                        self.send_json(
                            {"error": "Image dimensions too large"},
                            400
                        )
                        return


                    image.verify()


            except Exception:

                self.send_json(
                    {"error": "Invalid or unsafe image"},
                    400
                )
                return


            # SAVE IMAGE
            extension = ALLOWED_FORMATS[image.format]

            filename = uuid.uuid4().hex + extension

            image_path = UPLOAD_DIR / filename

            image_path.write_bytes(image_data)


            # PROCESS IMAGE
            try:

                result = process_image(image_path)


                # BUILD RESPONSE
                response = {

                    "success": True,

                    "image": "/uploads/" + filename,

                    "result": result,

                    "timestamp": time.time()

                }


                # BROADCAST TO DASHBOARDS
                publish_update(response)


                # RESPOND TO UPLOADER
                self.send_json(response)


            except Exception as e:

                print("Processing error:", repr(e))

                self.send_json(
                    {"error": "Image processing failed"},
                    500
                )


        except (ValueError, OSError, UnicodeError) as e:

            print("Request error:", repr(e))

            self.send_json(
                {"error": "Invalid request"},
                400
            )



# =========================
# START SERVER + NGROK
# =========================

server = ThreadingHTTPServer(
    (HOST, PORT),
    Handler
)

server.daemon_threads = True

tunnel = None

try:
    # Find ngrok executable
    ngrok = shutil.which("ngrok")

    if not ngrok:
        raise FileNotFoundError(
            "ngrok is not installed or not in PATH"
        )

    # Check policy file
    if not POLICY_FILE.is_file():
        raise FileNotFoundError(
            f"Missing ngrok policy: {POLICY_FILE}"
        )

    print(f"Using policy: {POLICY_FILE}")

    # Check ngrok authentication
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

    # Start ngrok with traffic policy
    ngrok_command = [
        ngrok,
        "http",
        f"--domain={NGROK_DOMAIN}",
        f"--traffic-policy-file={POLICY_FILE}",
        str(PORT)
    ]

    print("\nStarting ngrok...")
    print("Domain:", NGROK_DOMAIN)
    print("Policy:", POLICY_FILE)

    tunnel = subprocess.Popen(
        ngrok_command,
        cwd=str(BASE_DIR)
    )

    # Give ngrok time to initialize
    time.sleep(2)

    if tunnel.poll() is not None:
        raise RuntimeError(
            f"ngrok exited with code {tunnel.returncode}"
        )

    print("\nNGROK STARTED SUCCESSFULLY")
    print(f"Public URL: https://{NGROK_DOMAIN}")

except Exception as e:

    print(f"\n!!! Tunnel error: {e} !!!")
    print("Running without ngrok.")

print(f"\nServer running at http://{HOST}:{PORT}")

try:

    server.serve_forever()

except KeyboardInterrupt:

    print("\nHalting...")

finally:

    print("\nShutting down server...")

    server.shutdown()
    server.server_close()

    if tunnel and tunnel.poll() is None:

        print("Stopping ngrok...")

        tunnel.terminate()

        try:
            tunnel.wait(timeout=5)

        except subprocess.TimeoutExpired:
            tunnel.kill()
            tunnel.wait()
    shutil.rmtree("src/uploads", ignore_errors=True)

    print("Halted.")
