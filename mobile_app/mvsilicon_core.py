import json
import math
import os
import time
import requests

PROFILE_T1PLUS = "Mạch T1plus (ACPWorkbench_V2.44.2.exe)"
PROFILE_NS140 = "Mạch NS140ver2 (ACPWorkbench.exe V2.39.9)"

BOARD_PROFILES = {
    PROFILE_T1PLUS: {
        "short_name": "T1plus",
        "default_ini": "ACPWorkbench_t1_plus.ini",
        "supports_float_eq": False,
        "supports_3band_drc": False,
        "exciter_min_hz": 1000,
        "backup_ctrls": [0x04, 0x09, 0x0A, 0x81, 0x97, 0x99, 0x9E, 0x9F, 0xA4, 0xA7, 0xA8, 0xB1],
    },
    PROFILE_NS140: {
        "short_name": "NS140ver2",
        "default_ini": "ACPWorkbench_ns140.ini",
        "supports_float_eq": True,
        "supports_3band_drc": True,
        "exciter_min_hz": 300,
        "backup_ctrls": [
            0x04, 0x09, 0x0A, 0x81, 0x92, 0x97, 0x98, 0x99, 0x9C,
            0x9E, 0x9F, 0xA4, 0xA7, 0xA8, 0xB1, 0xBD, 0xBE, 0xBF, 0xC0,
        ],
    },
}


class MVSiliconProtocol:
    @staticmethod
    def build_packet(ctrl: int, data: bytes = b"") -> bytes:
        return bytes([0xA5, 0x5A, ctrl & 0xFF, len(data) & 0xFF]) + data + bytes([0x16])

    @staticmethod
    def cmd_handshake() -> bytes:
        return MVSiliconProtocol.build_packet(0x00)

    @staticmethod
    def cmd_sys_status() -> bytes:
        return MVSiliconProtocol.build_packet(0x02)

    @staticmethod
    def cmd_query(ctrl: int) -> bytes:
        return MVSiliconProtocol.build_packet(ctrl)

    @staticmethod
    def cmd_save_flash() -> bytes:
        return MVSiliconProtocol.build_packet(0xFD)

    @staticmethod
    def extract_valid_frame(raw: bytes, expected_ctrl: int) -> bytes | None:
        if not raw:
            return None
        idx = raw.find(b"\xA5\x5A")
        if idx == -1 or idx + 5 > len(raw):
            return None
        ctrl = raw[idx + 2]
        ln = raw[idx + 3]
        end = idx + 4 + ln
        if ctrl != (expected_ctrl & 0xFF) or end >= len(raw) or raw[end] != 0x16:
            return None
        return raw[idx : end + 1]

    @staticmethod
    def detect_profile_from_fw(fw_bytes: bytes) -> str:
        # FW 2.26.0 - 2.39.x -> NS140ver2; >= 2.40.0 or < 2.26.0 -> T1plus
        if len(fw_bytes) >= 7:
            major, minor = fw_bytes[5], fw_bytes[6]
            if (major == 2 and 26 <= minor <= 39):
                return PROFILE_NS140
            if (major == 2 and minor >= 40) or major > 2 or major < 2:
                return PROFILE_T1PLUS
        return PROFILE_NS140


def compute_acoustic_physics(h_cm: float, w_cm: float, d_cm: float, vol_l: float) -> dict:
    vol = vol_l if vol_l > 0 else max(0.5, (h_cm * w_cm * d_cm) / 1000.0)
    f_hpf = max(35, min(85, int(round(58.0 * (10.0 / vol) ** 0.25))))
    baffle_step = int(round(11500.0 / max(10.0, w_cm)))
    standing_wave = int(round(17150.0 / max(10.0, max(h_cm, d_cm))))
    return {
        "vol_l": round(vol, 2),
        "f_hpf_hz": f_hpf,
        "baffle_step_hz": baffle_step,
        "standing_wave_hz": standing_wave,
    }


def generate_offline_dsp(physics: dict, profile: dict) -> dict:
    hpf_hz = int(physics.get("f_hpf_hz", 45))
    sw_hz = int(physics.get("standing_wave_hz", 480))
    bs_hz = int(physics.get("baffle_step_hz", 330))
    return {
        "analysis": (
            f"[Offline Acoustic Engine - {profile['short_name']}] "
            f"HPF {hpf_hz}Hz, Baffle Step {bs_hz}Hz, Triệt sóng đứng {sw_hz}Hz."
        ),
        "pre_eq": [
            {"band": 0, "en": 1, "type": 4, "f0": hpf_hz, "q": 0.71, "gain": 0.0, "note": f"HPF bảo vệ Bass ({hpf_hz}Hz)"},
            {"band": 1, "en": 1, "type": 1, "f0": bs_hz, "q": 0.71, "gain": -1.5, "note": f"Baffle Step ({bs_hz}Hz)"},
            {"band": 2, "en": 1, "type": 0, "f0": sw_hz, "q": 4.0, "gain": -2.5, "note": f"Triệt sóng đứng ({sw_hz}Hz)"},
        ],
        "out_eq": [
            {"band": 0, "en": 1, "type": 0, "f0": 65, "q": 1.2, "gain": 1.5, "note": "Bass lực & chắc"},
            {"band": 1, "en": 1, "type": 0, "f0": 1200, "q": 1.0, "gain": 1.0, "note": "Mid ngọt rõ lời"},
            {"band": 2, "en": 1, "type": 2, "f0": 8000, "q": 0.71, "gain": 1.5, "note": "Treble sáng thoáng"},
        ],
    }


def _extract_json_object(text: str) -> dict:
    start = text.find("{")
    if start == -1:
        raise ValueError("AI không trả về JSON hợp lệ.")
    depth, in_str, esc = 0, False, False
    for idx in range(start, len(text)):
        ch = text[idx]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return json.loads(text[start : idx + 1])
    raise ValueError("JSON bị cắt cụt.")


def call_ai_api(provider: str, api_key: str, model_name: str, prompt: str) -> dict:
    if not api_key.strip():
        raise ValueError("Chưa nhập API Key.")
    sess = requests.Session()
    retry_codes = {429, 502, 503, 504}
    last_err = None
    for attempt in range(2):
        try:
            if "Codex" in provider:
                url = "https://codex.fosta.app/v1/chat/completions"
                headers = {"Authorization": f"Bearer {api_key.strip()}", "Content-Type": "application/json"}
                payload = {"model": model_name, "messages": [{"role": "user", "content": prompt}], "temperature": 0.2}
                resp = sess.post(url, headers=headers, json=payload, timeout=(6, 25))
                if resp.status_code in retry_codes and attempt == 0:
                    time.sleep(1.0)
                    continue
                resp.raise_for_status()
                text = resp.json()["choices"][0]["message"]["content"]
            else:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
                headers = {"x-goog-api-key": api_key.strip(), "Content-Type": "application/json"}
                payload = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.2}}
                resp = sess.post(url, headers=headers, json=payload, timeout=(6, 25))
                if resp.status_code in retry_codes and attempt == 0:
                    time.sleep(1.0)
                    continue
                resp.raise_for_status()
                text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            return _extract_json_object(text)
        except Exception as e:
            last_err = e
            if attempt == 0:
                time.sleep(1.0)
                continue
            raise last_err
