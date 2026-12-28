const connectionStatus =
    document.getElementById("connection-status");

const prediction =
    document.getElementById("prediction");

const similarity =
    document.getElementById("similarity");

const rejected =
    document.getElementById("rejected");

const resultImage =
    document.getElementById("result-image");

const matches =
    document.getElementById("matches");

const timestamp =
    document.getElementById("timestamp");


// Connect to Python SSE endpoint

const events = new EventSource("/events");


// Connection established

events.onopen = function() {

    connectionStatus.textContent =
        "Connected - Live updates active";

};


// Receive Python updates

events.onmessage = function(event) {

    const data = JSON.parse(event.data);

    if (!data.success) return;

    const result = data.result;

    // Prediction

    prediction.textContent =
        result.prediction ?? "Unknown";

    // Similarity

    similarity.textContent =
        result.similarity ?? "--";

    // Rejected

    rejected.textContent =
        result.rejected ?? "--";

    // Image

    resultImage.src =
        data.image + "?t=" + Date.now();

    resultImage.style.display = "block";


    // Other matches

    matches.replaceChildren();

    if (Array.isArray(result.matches)) {

        result.matches.forEach(match => {

            const item = document.createElement("li");

            item.textContent =
                typeof match === "object"
                    ? JSON.stringify(match)
                    : String(match);

            matches.appendChild(item);

        });

    }


    // Timestamp

    timestamp.textContent =
        data.timestamp
            ? new Date(data.timestamp * 1000).toLocaleString()
            : new Date().toLocaleString();

};


// Connection error

events.onerror = function() {

    connectionStatus.textContent =
        "Connection interrupted - Reconnecting...";

};
// =====================================
// CAMERA REMOTE CONTROL
// =====================================


async function captureNow() {
    const button = document.getElementById("captureBtn");
    const status = document.getElementById("cameraStatus");

    console.log("[CAMERA] Button clicked!");

    button.disabled = true;
    button.textContent = "Đang gửi yêu cầu...";
    status.textContent = "Đang liên hệ máy chủ...";

    try {
        const response = await fetch("/api/camera/capture", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "ngrok-skip-browser-warning": "true"
            },
            body: JSON.stringify({}),
            cache: "no-store"
        });

        const raw = await response.text();

        console.log("[CAMERA] HTTP:", response.status);
        console.log("[CAMERA] Response:", raw);

        let data;

        try {
            data = JSON.parse(raw);
        } catch {
            throw new Error(
                `Invalid server response: ${raw.slice(0, 150)}`
            );
        }

        if (!response.ok || !data.success) {
            throw new Error(
                data.error || `HTTP ${response.status}`
            );
        }

        status.textContent =
            "Đã gửi lệnh! Đang chờ ESP32-CAM...";

    } catch (error) {
        console.error("[CAMERA] Capture failed:", error);

        status.textContent = "Lỗi: " + error.message;

    } finally {
        button.disabled = false;
        button.textContent = "Chụp ảnh ngay";
    }
}

// Register click event explicitly
const captureButton = document.getElementById("captureBtn");

captureButton.addEventListener("click", captureNow);