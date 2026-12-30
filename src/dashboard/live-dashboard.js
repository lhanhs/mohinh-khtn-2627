/* Shared live-state connection for AGRIGUARD dashboard pages. */
(() => {
    "use strict";

    function connect(onState, onConnection, onTick) {
        let source = null;
        let stopped = false;
        let latestState = null;
        let tickHandle = null;

        const setConnection = (state, message) => {
            if (typeof onConnection === "function") onConnection(state, message);
        };

        const deliver = (state) => {
            if (!state) return;
            latestState = state;
            if (typeof onState === "function") onState(state);
        };

        fetch("/api/dashboard/state", { cache: "no-store" })
            .then((response) => {
                if (!response.ok) throw new Error(`HTTP ${response.status}`);
                return response.json();
            })
            .then(deliver)
            .catch(() => setConnection("offline", "Không thể tải dữ liệu ban đầu."));

        source = new EventSource("/events");
        source.onopen = () => setConnection("online", "Đang nhận dữ liệu trực tiếp.");
        source.onmessage = (event) => {
            try {
                deliver(JSON.parse(event.data));
                setConnection("online", "Đang nhận dữ liệu trực tiếp.");
            } catch (error) {
                console.error("Invalid dashboard event:", error);
            }
        };
        source.onerror = () => setConnection("reconnecting", "Mất kết nối tạm thời, đang kết nối lại...");
        if (typeof onTick === "function") {
            tickHandle = window.setInterval(() => onTick(latestState), 1000);
        }

        return () => {
            if (stopped) return;
            stopped = true;
            if (source) source.close();
            if (tickHandle !== null) window.clearInterval(tickHandle);
        };
    }

    function setImage(imageUpdate, imageElement, emptyElement) {
        const imageUrl = imageUpdate && imageUpdate.image;
        if (!imageUrl) {
            imageElement.removeAttribute("src");
            imageElement.hidden = true;
            if (emptyElement) emptyElement.hidden = false;
            return;
        }
        imageElement.src = `${imageUrl}${imageUrl.includes("?") ? "&" : "?"}t=${Date.now()}`;
        imageElement.hidden = false;
        if (emptyElement) emptyElement.hidden = true;
        imageElement.onerror = () => {
            imageElement.hidden = true;
            if (emptyElement) emptyElement.hidden = false;
        };
    }

    function formatDate(value) {
        if (value === null || value === undefined || value === "") return "Chưa có dữ liệu";
        let date;
        if (typeof value === "number" || /^\d+(\.\d+)?$/.test(String(value))) {
            const numeric = Number(value);
            date = new Date(numeric < 1e12 ? numeric * 1000 : numeric);
        } else {
            date = new Date(value);
        }
        return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString("vi-VN");
    }

    function formatNumber(value, digits = 1) {
        if (value === null || value === undefined || value === "") return "--";
        const number = Number(value);
        return Number.isFinite(number)
            ? number.toLocaleString("vi-VN", { maximumFractionDigits: digits })
            : "--";
    }

    function setText(id, value, fallback = "--") {
        const element = document.getElementById(id);
        if (element) element.textContent = value === null || value === undefined || value === "" ? fallback : String(value);
    }

    function connectionFreshness(telemetry) {
        if (!telemetry || !telemetry.received_at) return "unknown";
        const ageSeconds = Date.now() / 1000 - Number(telemetry.received_at);
        return ageSeconds <= 15 ? "online" : "stale";
    }

    window.AgriGuardLive = {
        connect,
        setImage,
        formatDate,
        formatNumber,
        setText,
        connectionFreshness,
    };
})();
