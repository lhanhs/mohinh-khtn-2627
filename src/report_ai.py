"""Local plant-health report generation using a small PyTorch language model."""
from __future__ import annotations
import os
import threading
from typing import Any

MODEL_NAME = os.getenv("REPORT_MODEL", "Qwen/Qwen2.5-0.5B-Instruct")
_model = None
_tokenizer = None
_lock = threading.Lock()

def _load_model():
    global _model, _tokenizer
    if _model is not None:
        return _tokenizer, _model
    with _lock:
        if _model is not None:
            return _tokenizer, _model
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        _tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
        _model = AutoModelForCausalLM.from_pretrained(
            MODEL_NAME, torch_dtype=torch.float32, low_cpu_mem_usage=True
        )
        _model.eval()
        return _tokenizer, _model

def _evidence_text(data: dict[str, Any]) -> str:
    result = data.get("result") or {}
    telemetry = data.get("telemetry") or {}
    fields = (
        ("Nhiệt độ không khí", "temperature_c", "°C"),
        ("Độ ẩm không khí", "humidity_pct", "%"),
        ("Độ ẩm đất", "soil_moisture_pct", "%"),
        ("Cường độ ánh sáng", "light_lux", "lux"),
    )
    readings = [
        f"{label}: {telemetry[key]} {unit}"
        for label, key, unit in fields
        if telemetry.get(key) is not None
    ]
    if not readings:
        readings_text = "Chưa nhận được số đo cảm biến."
    else:
        missing = [label for label, key, _ in fields if telemetry.get(key) is None]
        readings_text = "; ".join(readings)
        if missing:
            readings_text += "; chưa có dữ liệu: " + ", ".join(missing)

    automation = []
    if telemetry.get("pump_on") is not None:
        automation.append("máy bơm " + ("đang bật" if telemetry["pump_on"] else "đang tắt"))
    if telemetry.get("automation_enabled") is not None:
        automation.append("chế độ tự động " + ("đã bật" if telemetry["automation_enabled"] else "đã tắt"))
    if telemetry.get("last_watered"):
        automation.append("lần tưới gần nhất: " + str(telemetry["last_watered"]))
    automation_text = "; ".join(automation) if automation else "chưa có dữ liệu vận hành"

    return (
        f"Kết quả phân loại ảnh: {result.get('prediction', 'không có')}. "
        f"Độ tương đồng: {result.get('similarity', 'không có')}. "
        f"Các lớp khớp: {result.get('matches', {})}. "
        f"Số đo cảm biến: {readings_text}. "
        f"Tình trạng tự động hóa: {automation_text}."
    )


def _fallback_report(data: dict[str, Any]) -> str:
    result = data.get("result") or {}
    telemetry = data.get("telemetry") or {}
    prediction = str(result.get("prediction", "unknown"))
    similarity = result.get("similarity")
    names = {
        "healthy": "Cây được phân loại là khỏe mạnh",
        "cercospora": "Ảnh có dấu hiệu tương đồng với bệnh đốm lá Cercospora",
        "anthracnose": "Ảnh có dấu hiệu tương đồng với bệnh thán thư",
        "powdery_mildew": "Ảnh có dấu hiệu tương đồng với bệnh phấn trắng",
        "gray_mold": "Ảnh có dấu hiệu tương đồng với bệnh mốc xám",
        "unknown": "Chưa thể xác định tình trạng cây từ ảnh",
    }
    heading = names.get(prediction, f"Kết quả phân loại: {prediction}")
    confidence = f" Độ tương đồng mô hình: {similarity}." if similarity is not None else ""

    labels = (
        ("temperature_c", "Nhiệt độ không khí", "°C"),
        ("humidity_pct", "Độ ẩm không khí", "%"),
        ("soil_moisture_pct", "Độ ẩm đất", "%"),
        ("light_lux", "Cường độ ánh sáng", "lux"),
    )
    readings = [f"{label}: {telemetry[key]} {unit}" for key, label, unit in labels if telemetry.get(key) is not None]
    missing = [label for key, label, _ in labels if telemetry.get(key) is None]
    sensor_summary = "\n".join(readings) if readings else "Chưa nhận được số đo cảm biến."
    if missing:
        sensor_summary += "\nChưa có dữ liệu: " + ", ".join(missing) + "."

    system_lines = []
    if telemetry.get("automation_enabled") is not None:
        system_lines.append("Chế độ tự động: " + ("đã bật" if telemetry["automation_enabled"] else "đã tắt"))
    if telemetry.get("pump_on") is not None:
        system_lines.append("Máy bơm: " + ("đang bật" if telemetry["pump_on"] else "đang tắt"))
    if telemetry.get("last_watered"):
        system_lines.append("Lần tưới gần nhất: " + str(telemetry["last_watered"]))
    system_summary = "\n".join(system_lines) if system_lines else "Chưa có dữ liệu vận hành."

    return (
        f"Đánh giá sơ bộ: {heading}.{confidence}\n\n"
        f"Số liệu môi trường:\n{sensor_summary}\n\n"
        f"Tình trạng tự động hóa:\n{system_summary}\n\n"
        "Lưu ý: Kết quả phân loại ảnh chỉ mang tính tham khảo, không phải chẩn đoán chắc chắn. "
        "Không kết luận cây khỏe hay bệnh chỉ từ một chỉ số đơn lẻ.\n\n"
        "Khuyến nghị chăm sóc: Theo dõi xu hướng nhiệt độ, độ ẩm không khí và độ ẩm đất qua nhiều lần đo; "
        "đối chiếu với ngưỡng vận hành đã thiết lập cho cây. Kiểm tra mặt trên và mặt dưới lá, thân và nụ hoa; "
        "loại bỏ lá hư hại đã rụng và vệ sinh dụng cụ chăm sóc. Tưới vào gốc theo nhu cầu thực tế, tránh để đất úng "
        "hoặc để nước đọng lâu trên lá. Nếu xuất hiện đốm lan rộng, mốc hoặc cây suy yếu, hãy cách ly cây và "
        "kiểm tra lại với ảnh rõ nét hơn.\n\n"
        "Độ tin cậy: Báo cáo dựa trên ảnh và các số đo thực sự được gửi lên máy chủ; cần theo dõi thực tế để xác nhận."
    )

def generate_report(data: dict[str, Any]) -> tuple[str, str]:
    """Return report and engine label. Falls back safely if model is unavailable."""
    try:
        import torch
        tokenizer, model = _load_model()
        prompt = (
            "Bạn là trợ lý chăm sóc cây cẩm tú cầu. Viết báo cáo ngắn với các "
            "mục Đánh giá, Bằng chứng, Khuyến nghị chăm sóc, Giới hạn dữ liệu. "
            "Chỉ suy luận từ dữ liệu cung cấp. Không bịa số đo và không khẳng "
            "định bệnh chắc chắn từ phân loại ảnh. Nếu thiếu cảm biến, nói rõ.\n"
            f"Dữ liệu: {_evidence_text(data)}"
        )
        messages = [
            {"role": "system", "content": "Bạn là trợ lý chăm sóc cây, thận trọng và dựa trên bằng chứng."},
            {"role": "user", "content": prompt},
        ]
        rendered = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = tokenizer(rendered, return_tensors="pt")
        with torch.inference_mode():
            output = model.generate(
                **inputs, max_new_tokens=350, do_sample=False,
                repetition_penalty=1.08, pad_token_id=tokenizer.eos_token_id
            )
        generated = output[0][inputs["input_ids"].shape[1]:]
        report = tokenizer.decode(generated, skip_special_tokens=True).strip()
        if not report:
            raise RuntimeError("Mô hình trả về nội dung rỗng")
        return report, "pytorch:" + MODEL_NAME
    except Exception as exc:
        return _fallback_report(data), "fallback (local model unavailable): " + str(exc)
