/* Homepage summary: one live snapshot supplies both camera and plant data. */
(() => {
    "use strict";
    const $ = (id) => document.getElementById(id);
    const image = $("result-image");
    const empty = $("home-image-empty");

    function update(state) {
        if (!state) return;
        const telemetry = state.telemetry || null;
        const imageUpdate = state.image || null;
        const result = imageUpdate && imageUpdate.result ? imageUpdate.result : null;

        AgriGuardLive.setImage(imageUpdate, image, empty);
        $("home-image-time").textContent = imageUpdate && imageUpdate.timestamp
            ? AgriGuardLive.formatDate(imageUpdate.timestamp) : "Chưa có ảnh";
        const labels = {
            healthy: "Khỏe mạnh",
            cercospora: "Đốm lá Cercospora",
            anthracnose: "Bệnh thán thư",
            powdery_mildew: "Bệnh phấn trắng",
            gray_mold: "Bệnh mốc xám",
            unknown: "Chưa xác định"
        };
        const prediction = result && result.prediction ? String(result.prediction) : null;
        $("home-prediction").textContent = prediction
            ? (labels[prediction.toLowerCase()] || prediction) : "Chưa có kết quả";

        $("home-temperature").textContent = AgriGuardLive.formatNumber(telemetry && telemetry.temperature_c);
        $("home-humidity").textContent = AgriGuardLive.formatNumber(telemetry && telemetry.humidity_pct);
        $("home-soil").textContent = AgriGuardLive.formatNumber(telemetry && telemetry.soil_moisture_pct);
        $("home-light").textContent = AgriGuardLive.formatNumber(telemetry && telemetry.light_lux, 0);
        $("home-data-time").textContent = telemetry && telemetry.received_at
            ? `Dữ liệu cảm biến cập nhật: ${AgriGuardLive.formatDate(telemetry.received_at)}`
            : "Chưa nhận dữ liệu cảm biến.";
    }

    function connection(state, message) {
        $("home-connection").lastChild.textContent = ` ${message}`;
        $("home-indicator").className = `status-dot ${state === "online" ? "is-online" : state === "reconnecting" ? "is-warning" : "is-offline"}`;
    }

    function tick(state) {
        const freshness = AgriGuardLive.connectionFreshness(state && state.telemetry);
        if (freshness === "stale") {
            $("home-connection").lastChild.textContent = " ESP32 chưa gửi gói dữ liệu mới trong hơn 15 giây.";
            $("home-indicator").className = "status-dot is-warning";
        } else if (freshness === "unknown") {
            $("home-connection").lastChild.textContent = " Máy chủ đang chờ gói dữ liệu đầu tiên từ ESP32.";
            $("home-indicator").className = "status-dot is-offline";
        }
    }

    AgriGuardLive.connect(update, connection, tick);
})();
