import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

import requests

try:
    import webview
except ImportError:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "pywebview"])
    import webview

try:
    import serial
    import serial.tools.list_ports
except ImportError:
    serial = None

try:
    import hid
except ImportError:
    hid = None


APP_DIR = os.path.dirname(os.path.abspath(__file__))
BACKUP_DIR = os.path.join(APP_DIR, "backups")
SIGNATURE_FILE = os.path.join(APP_DIR, "board_signatures.json")


def db_to_q312(db: float) -> int:
    val = int(round(4096.0 * (10.0 ** (db / 20.0))))
    return max(0, min(0x3FFF, val))


def q312_to_db(val: int) -> float:
    if val <= 0:
        return -72.0
    return round(20.0 * math.log10(val / 4096.0), 2)


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _pad4(lst, default):
    if not isinstance(lst, list):
        lst = [default] * 4
    out = list(lst[:4])
    while len(out) < 4:
        out.append(out[-1] if out else default)
    return out


def parse_ver_tuple(ver_str: str) -> tuple[int, int, int]:
    try:
        parts = [int(x) for x in ver_str.split(".")[:3]]
        while len(parts) < 3:
            parts.append(0)
        return tuple(parts)
    except Exception:
        return (0, 0, 0)


# ==============================================================================
# 1. HỒ SƠ TÁCH BIỆT 2 MẠCH & BỘ NHẬN DIỆN TỰ ĐỘNG THEO FIRMWARE
# ==============================================================================
PROFILE_T1PLUS = "Mạch T1plus (ACPWorkbench_V2.44.2.exe)"
PROFILE_NS140 = "Mạch NS140ver2 (ACPWorkbench.exe V2.39.9)"

BOARD_PROFILES = {
    PROFILE_T1PLUS: {
        "short_name": "T1plus",
        "exe_name": "ACPWorkbench_V2.44.2.exe",
        "manual_ref": "a16577b54adf7ee8.pdf (Chuẩn 26 hiệu ứng, DRC 2-Band Butterworth + Full Band, Fixed-Point EQ)",
        "default_ini": "ACPWorkbench_t1_plus.ini",
        "supports_float_eq": False,
        "supports_3band_drc": False,
        "supports_mv3d_plus": False,
        "supports_stereo_widener": False,
        "supports_low_level_comp": False,
        "supports_dyn_eq": False,
        "supports_in_gains": False,
        "exciter_min_hz": 1000,
        "backup_ctrls": [0x04, 0x09, 0x0A, 0x81, 0x97, 0x99, 0x9E, 0x9F, 0xA4, 0xA7, 0xA8, 0xB1],
    },
    PROFILE_NS140: {
        "short_name": "NS140ver2",
        "exe_name": "ACPWorkbench.exe (V2.39.9)",
        "manual_ref": "ACPWorkbench-ENG.pdf & CHS V2.38.1 (Đủ 22 khối, DRC 3-Band LR4, Floating-Point EQ, MV3D+, LLC)",
        "default_ini": "ACPWorkbench_ns140.ini",
        "supports_float_eq": True,
        "supports_3band_drc": True,
        "supports_mv3d_plus": True,
        "supports_stereo_widener": True,
        "supports_low_level_comp": True,
        "supports_dyn_eq": True,
        "supports_in_gains": True,
        "exciter_min_hz": 300,
        "backup_ctrls": [
            0x04, 0x09, 0x0A, 0x81, 0x92, 0x97, 0x98, 0x99, 0x9B, 0x9C,
            0x9E, 0x9F, 0xA2, 0xA3, 0xA4, 0xA7, 0xA8, 0xAF, 0xB1, 0xBD, 0xBE, 0xBF, 0xC0,
        ],
    },
}


BOARD_SPEAKER_PROFILES = {
    PROFILE_T1PLUS: {
        "treble": ("Treble Ford 4 Ohm", "4000-20000", "40"),
        "mid": ("Pioneer 6 Ohm", "200-3500", "75"),
        "bass": ("Bombox 4", "58-180", "65"),
    },
    PROFILE_NS140: {
        "treble": ("Treble BMW 4 Ohm", "3500-20000", "15"),
        "mid": ("Pioneer 6 Ohm", "200-3500", "75"),
        "bass": ("B&O 2 coil", "50-200", "45"),
    },
}


def load_board_signatures() -> dict:
    if os.path.isfile(SIGNATURE_FILE):
        try:
            with open(SIGNATURE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_board_signature(fw: dict, profile_key: str):
    sigs = load_board_signatures()
    sig_id = f"type{fw['fw_type']}_fw{fw['fw_ver']}_lib{fw['lib_ver']}"
    sigs[sig_id] = profile_key
    with open(SIGNATURE_FILE, "w", encoding="utf-8") as f:
        json.dump(sigs, f, indent=2, ensure_ascii=False)
    return sig_id


def detect_profile_by_firmware(fw: dict) -> tuple[str, str]:
    """
    Trả về (profile_key, lý_do_nhận_diện) dựa trên chữ ký đã lưu hoặc dải phiên bản Firmware.
    """
    sig_id = f"type{fw['fw_type']}_fw{fw['fw_ver']}_lib{fw['lib_ver']}"
    sigs = load_board_signatures()
    if sig_id in sigs and sigs[sig_id] in BOARD_PROFILES:
        return sigs[sig_id], f"Khớp chữ ký đã lưu ({sig_id})"

    v = parse_ver_tuple(fw["fw_ver"])
    lib_v = parse_ver_tuple(fw.get("lib_ver", "0.0.0"))
    # BPxx Audio Play SDK v0.x (vd: 0.3.2) + Effect Lib >= 3.3.0 -> NS140ver2 (ACPWorkbench V2.39.9)
    if v < (1, 0, 0):
        if lib_v >= (3, 3, 0):
            return PROFILE_NS140, f"Tự nhận diện qua SDK v{fw['fw_ver']} & Effect Lib v{fw['lib_ver']} (nhánh NS140ver2 / V2.39.9)"
        return PROFILE_T1PLUS, f"Tự nhận diện qua SDK v{fw['fw_ver']} (nhánh T1plus / V2.44.2)"
    # Nhánh V2.40+ (ACPWorkbench_V2.44.2.exe) hoặc nhánh cũ < V2.26 (Manual V2.21.6) -> T1plus
    if v >= (2, 40, 0) or (v > (0, 0, 0) and v < (2, 26, 0)):
        return PROFILE_T1PLUS, f"Tự nhận diện qua FW v{fw['fw_ver']} (nhánh T1plus / V2.44.2)"
    # Nhánh V2.26.0 .. V2.39.x -> NS140ver2 (ACPWorkbench V2.39.9)
    return PROFILE_NS140, f"Tự nhận diện qua FW v{fw['fw_ver']} (nhánh NS140ver2 / V2.39.9)"


# ==============================================================================
# 2. TÍNH TOÁN ÂM HỌC THÙNG LOA & ĐẶC TÍNH CỦ LOA
# ==============================================================================
KNOWN_DRIVERS_TS = {
    "b&o": "B&O 2-coil (Fs=63.59Hz, Qts=0.750, Vas=4.659L, Dia=9.7cm, Z=4Ω/coil, Xmax=6.0mm, SPL=82.97dB)",
    "bo 2coil": "B&O 2-coil (Fs=63.59Hz, Qts=0.750, Vas=4.659L, Xmax=6.0mm, SPL=82.97dB)",
    "bombox 4": "Sub Boombox 4 inch hành trình dài (Fs ~55-62Hz, chịu tải 40-65W RMS, cần HPF 48-55Hz)",
    "pioneer": "Mid Pioneer 6 Ohm 60-75W (dải trung dày, mượt, hợp dải 220Hz - 3500Hz)",
    "treble dome": "Treble Dome 4 Ohm (độ nhạy cao, cần kiểm soát gắt 4-6kHz, mở sáng 8-14kHz)",
}


def compute_acoustic_physics(cfg: dict) -> dict:
    try:
        h, w, d, vol = max(5.0, float(cfg["height"])), max(5.0, float(cfg["width"])), max(5.0, float(cfg["depth"])), max(0.5, float(cfg["volume"]))
    except ValueError:
        h, w, d, vol = 20.0, 35.0, 18.0, 5.0

    f_mode_w, f_mode_h, f_mode_d = round(34300.0 / (2.0 * w)), round(34300.0 / (2.0 * h)), round(34300.0 / (2.0 * d))
    f_baffle = round(11500.0 / min(w, h))

    btype, bsub = cfg["box_type"], cfg["box_subtype"]
    if btype == "Cộng hưởng":
        fb_est = {"BB2": 58, "BB3": 54, "BB4": 50}.get(bsub, 52)
        hpf_rec = max(42, fb_est - 6)
        box_note = f"Thùng cộng hưởng {bsub} (Fb ~{fb_est}Hz). Cắt HPF dốc dưới {hpf_rec}Hz bảo vệ màng cộng hưởng."
    elif btype == "Thông hơi":
        fb_est = 60 if vol <= 6.5 else 52
        hpf_rec = max(42, fb_est - 8)
        box_note = f"Thùng thông hơi ({bsub}, {vol}L, Fb ~{fb_est}Hz). Cắt HPF {hpf_rec}Hz triệt phì hơi và bảo vệ màng."
    else:
        fb_est, hpf_rec = 70, 45
        box_note = f"Thùng kín ({vol}L). Cần hạ nhẹ đỉnh bump 85-130Hz nếu Qts cao và cắt HPF {hpf_rec}Hz."

    matched_ts = []
    combined = f"{cfg['treble_driver']} {cfg['mid_driver']} {cfg['bass_driver']}".lower()
    for key, desc in KNOWN_DRIVERS_TS.items():
        if key in combined:
            matched_ts.append(desc)

    return {
        "modes_hz": [f_mode_w, f_mode_h, f_mode_d],
        "baffle_step_hz": f_baffle,
        "fb_est_hz": fb_est,
        "hpf_rec_hz": hpf_rec,
        "box_note": box_note,
        "matched_ts": matched_ts,
    }


# ==============================================================================
# 3. GIAO THỨC MVSILICON (HỖ TRỢ ĐA PHIÊN BẢN T1PLUS & NS140VER2)
# ==============================================================================
class MVSiliconProtocol:
    CTRL_FW_INFO = 0x00
    CTRL_SYS_STATUS = 0x02
    CTRL_ADC0 = 0x04
    CTRL_DAC0 = 0x09
    CTRL_DAC1 = 0x0A
    CTRL_MUSIC_NS = 0x81
    CTRL_LOW_LVL_COMP = 0x92
    CTRL_MV3D = 0x97
    CTRL_MV3D_PLUS = 0x98
    CTRL_MVBASS = 0x99
    CTRL_MVBASS_CLASSIC = 0x9B
    CTRL_STEREO_WIDE = 0x9C
    CTRL_EXCITER = 0x9E
    CTRL_PHASE = 0x9F
    CTRL_DYN_EQ_LOW = 0xA2
    CTRL_DYN_EQ_HIGH = 0xA3
    CTRL_MUSIC_DRC = 0xA4
    CTRL_MUSIC_PRE_EQ = 0xA7
    CTRL_MUSIC_OUT_EQ = 0xA8
    CTRL_MUSIC_EQ_DRC = 0xAF
    CTRL_MUSIC_OUT_GAIN = 0xB1
    CTRL_I2S_IN_GAIN = 0xBD
    CTRL_BT_IN_GAIN = 0xBE
    CTRL_USB_IN_GAIN = 0xBF
    CTRL_SPDIF_IN_GAIN = 0xC0
    CTRL_SAVE_FLASH = 0xFD

    @staticmethod
    def build_frame(ctrl_word: int, data: bytes = b"") -> bytes:
        return b"\xA5\x5A" + bytes([ctrl_word, len(data)]) + data + b"\x16"

    @classmethod
    def cmd_query(cls, ctrl_word: int) -> bytes:
        return cls.build_frame(ctrl_word, b"")

    @staticmethod
    def extract_valid_frame(raw: bytes, expected_ctrl: int) -> bytes | None:
        idx = raw.find(b"\xA5\x5A")
        while idx != -1 and idx + 5 <= len(raw):
            ctrl = raw[idx + 2]
            length = raw[idx + 3]
            end_idx = idx + 4 + length
            if end_idx < len(raw) and raw[end_idx] == 0x16 and ctrl == expected_ctrl:
                return raw[idx : end_idx + 1]
            idx = raw.find(b"\xA5\x5A", idx + 1)
        return None

    @staticmethod
    def _unpack_u16_params(frame: bytes) -> list[int]:
        if not frame or len(frame) < 7:
            return []
        data = frame[4:-1]
        if not data or data[0] != 0xFF:
            return []
        payload = data[1:]
        count = len(payload) // 2
        return list(struct.unpack(f"<{count}H", payload[: count * 2]))

    @staticmethod
    def _to_i16(u16: int) -> int:
        return u16 - 65536 if u16 >= 32768 else u16

    @classmethod
    def parse_fw_info(cls, frame: bytes) -> dict | None:
        if not frame or len(frame) < 12:
            return None
        data = frame[4:-1]
        if len(data) < 7:
            return None
        return {"fw_type": data[0], "fw_ver": f"{data[1]}.{data[2]}.{data[3]}", "lib_ver": f"{data[4]}.{data[5]}.{data[6]}"}

    @classmethod
    def parse_sys_status(cls, frame: bytes) -> dict | None:
        if not frame or len(frame) < 14:
            return None
        data = frame[4:-1]
        if data[0] != 0xFF or len(data) < 10:
            return None
        mem_kb, cpu_mcps, changed, cpu_max, mem_max = struct.unpack("<HHBHH", data[1:10])
        return {"mem_kb": mem_kb, "mem_max_kb": mem_max, "cpu_mcps": cpu_mcps, "cpu_max_mhz": cpu_max, "changed": changed}

    @classmethod
    def parse_eq_frame(cls, frame: bytes) -> tuple[int, float, int, list[dict]]:
        p = cls._unpack_u16_params(frame)
        en = p[0] if len(p) > 0 else 0
        pregain_db = round(cls._to_i16(p[1]) / 256.0, 2) if len(p) > 1 else 0.0
        use_float = p[2] if len(p) > 2 else 0
        bands = []
        for i in range(10):
            base = 3 + i * 5
            if len(p) >= base + 5:
                bands.append({
                    "band": i + 1, "enable": 1 if p[base] else 0, "type": p[base + 1],
                    "f0": p[base + 2], "q": round(p[base + 3] / 1024.0, 3),
                    "gain_db": round(cls._to_i16(p[base + 4]) / 256.0, 2), "note": "Đọc từ chip",
                })
            else:
                bands.append({"band": i + 1, "enable": 0, "type": 0, "f0": 1000, "q": 0.707, "gain_db": 0.0, "note": ""})
        return en, pregain_db, use_float, bands

    @classmethod
    def parse_chip_snapshot(cls, frames: dict[int, bytes]) -> dict:
        p_adc0 = cls._unpack_u16_params(frames.get(cls.CTRL_ADC0, b""))
        p_dac0 = cls._unpack_u16_params(frames.get(cls.CTRL_DAC0, b""))
        p_dac1 = cls._unpack_u16_params(frames.get(cls.CTRL_DAC1, b""))

        audio_module = {
            "adc0_fade_ms": p_adc0[7] if len(p_adc0) > 7 else 0,
            "adc0_dc_blocker": p_adc0[9] if len(p_adc0) > 9 else 1,
            "dac0_left_db": q312_to_db(p_dac0[3]) if len(p_dac0) > 3 else 0.0,
            "dac0_right_db": q312_to_db(p_dac0[4]) if len(p_dac0) > 4 else 0.0,
            "dac0_dither": 1 if (len(p_dac0) > 5 and p_dac0[5]) else 0,
            "dac0_scramble": p_dac0[6] if len(p_dac0) > 6 else 0,
            "dac0_mode": p_dac0[7] if len(p_dac0) > 7 else 0,
            "dac0_fade_ms": p_dac0[11] if len(p_dac0) > 11 else 0,
            "dac1_vol_db": q312_to_db(p_dac1[3]) if len(p_dac1) > 3 else 0.0,
        }

        _, pre_pg, pre_fl, pre_bands = cls.parse_eq_frame(frames.get(cls.CTRL_MUSIC_PRE_EQ, b""))
        _, out_pg, out_fl, out_bands = cls.parse_eq_frame(frames.get(cls.CTRL_MUSIC_OUT_EQ, b""))

        p_drc = cls._unpack_u16_params(frames.get(cls.CTRL_MUSIC_DRC, b""))
        drc = {
            "enable": p_drc[0] if len(p_drc) > 0 else 0,
            "mode": p_drc[1] if len(p_drc) > 1 else 0,
            "cf_type": p_drc[2] if len(p_drc) > 2 else 1,
            "fc1": p_drc[5] if len(p_drc) > 5 else 240,
            "fc2": p_drc[6] if len(p_drc) > 6 else 3000,
            "thresholds_db": [round(cls._to_i16(p_drc[7 + i]) / 100.0, 2) for i in range(4)] if len(p_drc) >= 11 else [0.0]*4,
            "ratios": [p_drc[11 + i] for i in range(4)] if len(p_drc) >= 15 else [100]*4,
            "attacks_ms": [p_drc[15 + i] for i in range(4)] if len(p_drc) >= 19 else [1]*4,
            "releases_ms": [p_drc[19 + i] for i in range(4)] if len(p_drc) >= 23 else [1000]*4,
            "pregains_db": [q312_to_db(p_drc[23 + i]) for i in range(4)] if len(p_drc) >= 27 else [0.0]*4,
        }

        p_ns = cls._unpack_u16_params(frames.get(cls.CTRL_MUSIC_NS, b""))
        p_llc = cls._unpack_u16_params(frames.get(cls.CTRL_LOW_LVL_COMP, b""))
        p_3d = cls._unpack_u16_params(frames.get(cls.CTRL_MV3D, b""))
        p_3dp = cls._unpack_u16_params(frames.get(cls.CTRL_MV3D_PLUS, b""))
        p_vb = cls._unpack_u16_params(frames.get(cls.CTRL_MVBASS, b""))
        p_sw = cls._unpack_u16_params(frames.get(cls.CTRL_STEREO_WIDE, b""))
        p_ex = cls._unpack_u16_params(frames.get(cls.CTRL_EXCITER, b""))
        p_ph = cls._unpack_u16_params(frames.get(cls.CTRL_PHASE, b""))
        p_og = cls._unpack_u16_params(frames.get(cls.CTRL_MUSIC_OUT_GAIN, b""))
        p_ig = cls._unpack_u16_params(frames.get(cls.CTRL_BT_IN_GAIN, b""))

        return {
            "analysis": "Đã đọc cấu hình hiện tại đang lưu trên chip. Hãy nhập yêu cầu mới và bấm Bước 1 để AI phân tích bản tốt hơn.",
            "audio_module": audio_module,
            "pre_eq_pregain_db": pre_pg,
            "out_eq_pregain_db": out_pg,
            "use_float_eq": 1 if (pre_fl or out_fl) else 0,
            "pre_eq_bands": pre_bands,
            "out_eq_bands": out_bands,
            "dyn_eq_enable": 0,
            "dyn_eq_low_bands": _sanitize_eq_list([]),
            "dyn_eq_high_bands": _sanitize_eq_list([]),
            "butterworth_hpf": {"enable": 0, "cut_freq": 50},
            "drc": drc,
            "low_level_comp": {
                "enable": p_llc[0] if len(p_llc) > 0 else 0,
                "threshold_db": round(cls._to_i16(p_llc[1]) / 100.0, 1) if len(p_llc) > 1 else -64.0,
                "gain_db": round(p_llc[2] / 100.0, 1) if len(p_llc) > 2 else 0.0,
                "attack_ms": p_llc[3] if len(p_llc) > 3 else 10,
                "release_ms": p_llc[4] if len(p_llc) > 4 else 1000,
            },
            "mvbass": {
                "enable": p_vb[0] if len(p_vb) > 0 else 0,
                "cutoff_hz": p_vb[1] if len(p_vb) > 1 else 60,
                "intensity": p_vb[2] if len(p_vb) > 2 else 0,
                "enhanced": p_vb[3] if len(p_vb) > 3 else 1,
            },
            "exciter": {
                "enable": p_ex[0] if len(p_ex) > 0 else 0,
                "cutoff_hz": p_ex[1] if len(p_ex) > 1 else 1000,
                "dry": p_ex[2] if len(p_ex) > 2 else 100,
                "wet": p_ex[3] if len(p_ex) > 3 else 0,
            },
            "mv3d_plus": {"enable": p_3dp[0] if len(p_3dp) > 0 else 0, "intensity": p_3dp[1] if len(p_3dp) > 1 else 0},
            "mv3d": {"enable": p_3d[0] if len(p_3d) > 0 else 0, "intensity": p_3d[1] if len(p_3d) > 1 else 0},
            "stereo_widener": {"enable": p_sw[0] if len(p_sw) > 0 else 0, "shaping": p_sw[1] if len(p_sw) > 1 else 1},
            "noise_suppressor": {
                "enable": p_ns[0] if len(p_ns) > 0 else 0,
                "threshold_db": round(cls._to_i16(p_ns[1]) / 100.0, 1) if len(p_ns) > 1 else -65.0,
                "ratio": p_ns[2] if len(p_ns) > 2 else 2,
                "attack_ms": p_ns[3] if len(p_ns) > 3 else 2,
                "release_ms": p_ns[4] if len(p_ns) > 4 else 100,
            },
            "phase_control": {"enable": p_ph[0] if len(p_ph) > 0 else 0, "invert_180": p_ph[1] if len(p_ph) > 1 else 0},
            "in_gain_db": q312_to_db(p_ig[2]) if len(p_ig) > 2 else 0.0,
            "out_gain_db": q312_to_db(p_og[2]) if len(p_og) > 2 else 0.0,
        }

    @classmethod
    def build_profile_packets(cls, dsp: dict, profile: dict) -> list[bytes]:
        pkts = []
        am = dsp["audio_module"]
        pkts.extend([
            cls.build_frame(cls.CTRL_ADC0, struct.pack("<BH", 7, int(am["adc0_fade_ms"]))),
            cls.build_frame(cls.CTRL_ADC0, struct.pack("<BH", 9, int(am["adc0_dc_blocker"]))),
            cls.build_frame(cls.CTRL_DAC0, struct.pack("<BH", 3, db_to_q312(float(am["dac0_left_db"])))),
            cls.build_frame(cls.CTRL_DAC0, struct.pack("<BH", 4, db_to_q312(float(am["dac0_right_db"])))),
            cls.build_frame(cls.CTRL_DAC0, struct.pack("<BH", 5, int(am["dac0_dither"]))),
            cls.build_frame(cls.CTRL_DAC0, struct.pack("<BH", 6, int(am["dac0_scramble"]))),
            cls.build_frame(cls.CTRL_DAC0, struct.pack("<BH", 7, int(am["dac0_mode"]))),
            cls.build_frame(cls.CTRL_DAC0, struct.pack("<BH", 11, int(am["dac0_fade_ms"]))),
            cls.build_frame(cls.CTRL_DAC1, struct.pack("<BH", 3, db_to_q312(float(am["dac1_vol_db"])))),
        ])

        ns = dsp["noise_suppressor"]
        pkts.extend([
            cls.build_frame(cls.CTRL_MUSIC_NS, struct.pack("<BH", 0, int(ns["enable"]))),
            cls.build_frame(cls.CTRL_MUSIC_NS, struct.pack("<Bh", 1, int(round(ns["threshold_db"] * 100)))),
            cls.build_frame(cls.CTRL_MUSIC_NS, struct.pack("<BH", 2, int(ns["ratio"]))),
            cls.build_frame(cls.CTRL_MUSIC_NS, struct.pack("<BH", 3, int(ns["attack_ms"]))),
            cls.build_frame(cls.CTRL_MUSIC_NS, struct.pack("<BH", 4, int(ns["release_ms"]))),
        ])

        if profile["supports_low_level_comp"]:
            llc = dsp["low_level_comp"]
            pkts.extend([
                cls.build_frame(cls.CTRL_LOW_LVL_COMP, struct.pack("<BH", 0, int(llc["enable"]))),
                cls.build_frame(cls.CTRL_LOW_LVL_COMP, struct.pack("<Bh", 1, int(round(llc["threshold_db"] * 100)))),
                cls.build_frame(cls.CTRL_LOW_LVL_COMP, struct.pack("<BH", 2, int(round(llc["gain_db"] * 100)))),
                cls.build_frame(cls.CTRL_LOW_LVL_COMP, struct.pack("<BH", 3, int(llc["attack_ms"]))),
                cls.build_frame(cls.CTRL_LOW_LVL_COMP, struct.pack("<BH", 4, int(llc["release_ms"]))),
            ])

        m3 = dsp["mv3d"]
        pkts.extend([
            cls.build_frame(cls.CTRL_MV3D, struct.pack("<BH", 0, int(m3["enable"]))),
            cls.build_frame(cls.CTRL_MV3D, struct.pack("<BH", 1, int(m3["intensity"]))),
        ])
        if profile["supports_mv3d_plus"]:
            m3p = dsp["mv3d_plus"]
            pkts.extend([
                cls.build_frame(cls.CTRL_MV3D_PLUS, struct.pack("<BH", 0, int(m3p["enable"]))),
                cls.build_frame(cls.CTRL_MV3D_PLUS, struct.pack("<BH", 1, int(m3p["intensity"]))),
            ])

        vb = dsp["mvbass"]
        if profile["short_name"] == "NS140ver2":
            pkts.append(cls.build_frame(cls.CTRL_MVBASS_CLASSIC, struct.pack("<BH", 0, 0)))
        pkts.extend([
            cls.build_frame(cls.CTRL_MVBASS, struct.pack("<BH", 0, int(vb["enable"]))),
            cls.build_frame(cls.CTRL_MVBASS, struct.pack("<BH", 1, int(vb["cutoff_hz"]))),
            cls.build_frame(cls.CTRL_MVBASS, struct.pack("<BH", 2, int(vb["intensity"]))),
            cls.build_frame(cls.CTRL_MVBASS, struct.pack("<BH", 3, int(vb["enhanced"]))),
        ])

        if profile["supports_stereo_widener"]:
            sw = dsp["stereo_widener"]
            pkts.extend([
                cls.build_frame(cls.CTRL_STEREO_WIDE, struct.pack("<BH", 0, int(sw["enable"]))),
                cls.build_frame(cls.CTRL_STEREO_WIDE, struct.pack("<BH", 1, int(sw["shaping"]))),
            ])

        ex, ph = dsp["exciter"], dsp["phase_control"]
        pkts.extend([
            cls.build_frame(cls.CTRL_EXCITER, struct.pack("<BH", 0, int(ex["enable"]))),
            cls.build_frame(cls.CTRL_EXCITER, struct.pack("<BH", 1, int(ex["cutoff_hz"]))),
            cls.build_frame(cls.CTRL_EXCITER, struct.pack("<BH", 2, int(ex["dry"]))),
            cls.build_frame(cls.CTRL_EXCITER, struct.pack("<BH", 3, int(ex["wet"]))),
            cls.build_frame(cls.CTRL_PHASE, struct.pack("<BH", 0, int(ph["enable"]))),
            cls.build_frame(cls.CTRL_PHASE, struct.pack("<BH", 1, int(ph["invert_180"]))),
        ])

        drc = dsp["drc"]
        if profile["short_name"] == "NS140ver2":
            pkts.append(cls.build_frame(cls.CTRL_MUSIC_EQ_DRC, struct.pack("<BH", 0, 0)))
        ths = [int(round(float(x) * 100)) for x in drc["thresholds_db"]]
        rats = [int(x) for x in drc["ratios"]]
        atks = [int(x) for x in drc["attacks_ms"]]
        rels = [int(x) for x in drc["releases_ms"]]
        pgs = [db_to_q312(float(x)) for x in drc["pregains_db"]]
        pkts.extend([
            cls.build_frame(cls.CTRL_MUSIC_DRC, struct.pack("<BH", 0, int(drc["enable"]))),
            cls.build_frame(cls.CTRL_MUSIC_DRC, struct.pack("<BH", 1, int(drc["mode"]))),
            cls.build_frame(cls.CTRL_MUSIC_DRC, struct.pack("<BH", 2, int(drc["cf_type"]))),
            cls.build_frame(cls.CTRL_MUSIC_DRC, struct.pack("<BH", 3, 724)),
            cls.build_frame(cls.CTRL_MUSIC_DRC, struct.pack("<BH", 4, 724)),
            cls.build_frame(cls.CTRL_MUSIC_DRC, struct.pack("<BHH", 5, int(drc["fc1"]), int(drc["fc2"]))),
            cls.build_frame(cls.CTRL_MUSIC_DRC, struct.pack("<Bhhhh", 6, *ths)),
            cls.build_frame(cls.CTRL_MUSIC_DRC, struct.pack("<BHHHH", 7, *rats)),
            cls.build_frame(cls.CTRL_MUSIC_DRC, struct.pack("<BHHHH", 8, *atks)),
            cls.build_frame(cls.CTRL_MUSIC_DRC, struct.pack("<BHHHH", 9, *rels)),
            cls.build_frame(cls.CTRL_MUSIC_DRC, struct.pack("<BHHHH", 10, *pgs)),
        ])

        use_fl = dsp["use_float_eq"] if profile["supports_float_eq"] else 0
        for ctrl, pg, bands in (
            (cls.CTRL_MUSIC_PRE_EQ, dsp["pre_eq_pregain_db"], dsp["pre_eq_bands"]),
            (cls.CTRL_MUSIC_OUT_EQ, dsp["out_eq_pregain_db"], dsp["out_eq_bands"]),
        ):
            pkts.append(cls.build_frame(ctrl, struct.pack("<BH", 0, 1)))
            pkts.append(cls.build_frame(ctrl, struct.pack("<Bh", 1, int(round(pg * 256)))))
            if profile["supports_float_eq"]:
                pkts.append(cls.build_frame(ctrl, struct.pack("<BH", 2, int(use_fl))))
            for b in bands:
                base = 3 + (int(b["band"]) - 1) * 5
                pkts.extend([
                    cls.build_frame(ctrl, struct.pack("<BH", base + 0, int(b["enable"]))),
                    cls.build_frame(ctrl, struct.pack("<BH", base + 1, int(b["type"]))),
                    cls.build_frame(ctrl, struct.pack("<BH", base + 2, int(b["f0"]))),
                    cls.build_frame(ctrl, struct.pack("<BH", base + 3, int(round(float(b["q"]) * 1024)))),
                    cls.build_frame(ctrl, struct.pack("<Bh", base + 4, int(round(float(b["gain_db"]) * 256)))),
                ])

        out_q = db_to_q312(dsp["out_gain_db"])
        pkts.extend([
            cls.build_frame(cls.CTRL_MUSIC_OUT_GAIN, struct.pack("<BH", 0, 1)),
            cls.build_frame(cls.CTRL_MUSIC_OUT_GAIN, struct.pack("<BH", 1, 0)),
            cls.build_frame(cls.CTRL_MUSIC_OUT_GAIN, struct.pack("<BH", 2, out_q)),
        ])
        if profile["supports_in_gains"]:
            in_q = db_to_q312(dsp["in_gain_db"])
            for ctrl in (cls.CTRL_I2S_IN_GAIN, cls.CTRL_BT_IN_GAIN, cls.CTRL_USB_IN_GAIN, cls.CTRL_SPDIF_IN_GAIN):
                pkts.extend([
                    cls.build_frame(ctrl, struct.pack("<BH", 0, 1)),
                    cls.build_frame(ctrl, struct.pack("<BH", 1, 0)),
                    cls.build_frame(ctrl, struct.pack("<BH", 2, in_q)),
                ])
        return pkts

    @classmethod
    def cmd_save_flash(cls) -> bytes:
        return cls.build_frame(cls.CTRL_SAVE_FLASH, b"")


# ==============================================================================
# 4. KIỂM DUYỆT AN TOÀN THEO TỪNG MẠCH (T1PLUS vs NS140VER2)
# ==============================================================================
def _sanitize_eq_list(raw_bands, enforce_hpf_hz: int | None = None) -> list[dict]:
    if not isinstance(raw_bands, list):
        raw_bands = []
    out = []
    for i in range(10):
        if i < len(raw_bands) and isinstance(raw_bands[i], dict):
            b = raw_bands[i]
            en = 1 if int(b.get("enable", 0)) else 0
            ftype = int(_clamp(int(b.get("type", 0)), 0, 8))
            f0 = int(_clamp(int(b.get("f0", 1000)), 20, 20000))
            q = round(_clamp(float(b.get("q", 0.707)), 0.3, 10.0), 3)
            gain = round(_clamp(float(b.get("gain_db", 0.0)), -12.0, 10.0), 2)
            if ftype in (3, 4, 7, 8):
                gain = 0.0
            out.append({"band": i + 1, "enable": en, "type": ftype, "f0": f0, "q": q, "gain_db": gain, "note": str(b.get("note", ""))})
        else:
            out.append({"band": i + 1, "enable": 0, "type": 0, "f0": 1000, "q": 0.707, "gain_db": 0.0, "note": ""})
    if enforce_hpf_hz is not None and not any(b["enable"] == 1 and b["type"] in (4, 8) for b in out):
        out[0] = {"band": 1, "enable": 1, "type": 4, "f0": enforce_hpf_hz, "q": 0.707, "gain_db": 0.0, "note": f"HPF bảo vệ Bass ({enforce_hpf_hz}Hz)"}
    return out


def validate_and_sanitize_dsp(raw: dict, cfg: dict, physics: dict, profile: dict) -> dict:
    bass_power = float(cfg["bass_power"] or 30)
    swap_mode = 1 if cfg["channel_mode"] == "Kênh 2-1" else 0

    ram = raw.get("audio_module", {}) if isinstance(raw.get("audio_module"), dict) else {}
    audio_module = {
        "adc0_dc_blocker": 1 if int(ram.get("adc0_dc_blocker", 1)) else 0,
        "adc0_fade_ms": int(_clamp(int(ram.get("adc0_fade_ms", 10)), 0, 255)),
        "dac0_left_db": round(_clamp(float(ram.get("dac0_left_db", 0.0)), -12.0, 3.0), 2),
        "dac0_right_db": round(_clamp(float(ram.get("dac0_right_db", 0.0)), -12.0, 3.0), 2),
        "dac0_dither": 1 if int(ram.get("dac0_dither", 1)) else 0,
        "dac0_scramble": int(_clamp(int(ram.get("dac0_scramble", 1)), 0, 3)),
        "dac0_mode": swap_mode,
        "dac0_fade_ms": int(_clamp(int(ram.get("dac0_fade_ms", 10)), 0, 255)),
        "dac1_vol_db": round(_clamp(float(ram.get("dac1_vol_db", 0.0)), -12.0, 3.0), 2),
    }

    safe = {
        "analysis": str(raw.get("analysis", f"Đã tối ưu cấu hình mới tốt hơn bản cũ cho {profile['short_name']}.")),
        "audio_module": audio_module,
        "pre_eq_pregain_db": round(_clamp(float(raw.get("pre_eq_pregain_db", -1.0)), -12.0, 3.0), 2),
        "out_eq_pregain_db": round(_clamp(float(raw.get("out_eq_pregain_db", -1.0)), -12.0, 3.0), 2),
        "use_float_eq": (1 if int(raw.get("use_float_eq", 1)) else 0) if profile["supports_float_eq"] else 0,
        "pre_eq_bands": _sanitize_eq_list(raw.get("pre_eq_bands"), enforce_hpf_hz=physics["hpf_rec_hz"]),
        "out_eq_bands": _sanitize_eq_list(raw.get("out_eq_bands")),
        "dyn_eq_enable": (1 if int(raw.get("dyn_eq_enable", 0)) else 0) if profile["supports_dyn_eq"] else 0,
        "dyn_eq_low_bands": _sanitize_eq_list(raw.get("dyn_eq_low_bands")),
        "dyn_eq_high_bands": _sanitize_eq_list(raw.get("dyn_eq_high_bands")),
        "butterworth_hpf": {"enable": 0, "cut_freq": physics["hpf_rec_hz"]},
    }

    rd = raw.get("drc", {}) if isinstance(raw.get("drc"), dict) else {}
    def_th = -3.5 if bass_power >= 40 else -5.5
    if profile["supports_3band_drc"]:
        drc_mode = int(_clamp(int(rd.get("mode", 4)), 0, 4))
        cf_type = int(_clamp(int(rd.get("cf_type", 3)), 1, 4))
    else:
        drc_mode, cf_type = 2, 1
    fc1 = int(_clamp(int(rd.get("fc1", 250)), 60, 1000))
    fc2 = int(_clamp(int(rd.get("fc2", 3200)), fc1 + 200, 12000))
    safe["drc"] = {
        "enable": 1, "mode": drc_mode, "cf_type": cf_type, "fc1": fc1, "fc2": fc2,
        "thresholds_db": [round(_clamp(float(x), -30.0, -0.5), 2) for x in _pad4(rd.get("thresholds_db"), def_th)],
        "ratios": [int(_clamp(int(x), 2, 100)) for x in _pad4(rd.get("ratios"), 12)],
        "attacks_ms": [int(_clamp(int(x), 1, 50)) for x in _pad4(rd.get("attacks_ms"), 2)],
        "releases_ms": [int(_clamp(int(x), 50, 1500)) for x in _pad4(rd.get("releases_ms"), 250)],
        "pregains_db": [round(_clamp(float(x), -6.0, 3.0), 2) for x in _pad4(rd.get("pregains_db"), 0.0)],
    }

    rllc = raw.get("low_level_comp", {}) if isinstance(raw.get("low_level_comp"), dict) else {}
    safe["low_level_comp"] = {
        "enable": (1 if int(rllc.get("enable", 0)) else 0) if profile["supports_low_level_comp"] else 0,
        "threshold_db": round(_clamp(float(rllc.get("threshold_db", -60.0)), -90.0, -30.0), 1),
        "gain_db": round(_clamp(float(rllc.get("gain_db", 6.0)), 0.0, 18.0), 1),
        "attack_ms": int(_clamp(int(rllc.get("attack_ms", 10)), 1, 100)),
        "release_ms": int(_clamp(int(rllc.get("release_ms", 500)), 50, 2000)),
    }

    rvb = raw.get("mvbass", {}) if isinstance(raw.get("mvbass"), dict) else {}
    safe["mvbass"] = {
        "enable": 1 if int(rvb.get("enable", 1)) else 0,
        "cutoff_hz": int(_clamp(int(rvb.get("cutoff_hz", physics["fb_est_hz"] + 15)), 35, 180)),
        "intensity": int(_clamp(int(rvb.get("intensity", 20)), 0, 45)),
        "enhanced": 1 if int(rvb.get("enhanced", 1)) else 0,
    }

    rex = raw.get("exciter", {}) if isinstance(raw.get("exciter"), dict) else {}
    safe["exciter"] = {
        "enable": 1 if int(rex.get("enable", 1)) else 0,
        "cutoff_hz": int(_clamp(int(rex.get("cutoff_hz", 3200)), profile["exciter_min_hz"], 10000)),
        "dry": int(_clamp(int(rex.get("dry", 100)), 50, 100)),
        "wet": int(_clamp(int(rex.get("wet", 22)), 0, 45)),
    }

    r3p = raw.get("mv3d_plus", {}) if isinstance(raw.get("mv3d_plus"), dict) else {}
    r3d = raw.get("mv3d", {}) if isinstance(raw.get("mv3d"), dict) else {}
    p_en = (1 if int(r3p.get("enable", 0)) else 0) if profile["supports_mv3d_plus"] else 0
    d_en = 0 if p_en else (1 if int(r3d.get("enable", 0)) else 0)
    safe["mv3d_plus"] = {"enable": p_en, "intensity": int(_clamp(int(r3p.get("intensity", 20)), 0, 60))}
    safe["mv3d"] = {"enable": d_en, "intensity": int(_clamp(int(r3d.get("intensity", 20)), 0, 60))}

    rsw = raw.get("stereo_widener", {}) if isinstance(raw.get("stereo_widener"), dict) else {}
    safe["stereo_widener"] = {
        "enable": (1 if int(rsw.get("enable", 0)) else 0) if profile["supports_stereo_widener"] else 0,
        "shaping": 1 if int(rsw.get("shaping", 1)) else 0,
    }

    rns = raw.get("noise_suppressor", {}) if isinstance(raw.get("noise_suppressor"), dict) else {}
    safe["noise_suppressor"] = {
        "enable": 1 if int(rns.get("enable", 1)) else 0,
        "threshold_db": round(_clamp(float(rns.get("threshold_db", -65.0)), -85.0, -45.0), 1),
        "ratio": int(_clamp(int(rns.get("ratio", 2)), 1, 10)),
        "attack_ms": int(_clamp(int(rns.get("attack_ms", 2)), 1, 50)),
        "release_ms": int(_clamp(int(rns.get("release_ms", 150)), 20, 1000)),
    }

    rph = raw.get("phase_control", {}) if isinstance(raw.get("phase_control"), dict) else {}
    safe["phase_control"] = {
        "enable": 1 if int(rph.get("enable", 0)) else 0,
        "invert_180": 1 if int(rph.get("invert_180", 0)) else 0,
    }

    safe["in_gain_db"] = round(_clamp(float(raw.get("in_gain_db", 0.0)), -6.0, 0.0), 2) if profile["supports_in_gains"] else 0.0
    safe["out_gain_db"] = round(_clamp(float(raw.get("out_gain_db", 0.0)), -12.0, 4.0), 2)
    return safe


# ==============================================================================
# 5. PROMPT AI THÔNG MINH & GỌI API
# ==============================================================================
def build_ai_prompt(cfg: dict, physics: dict, profile: dict, old_chip_dsp: dict | None) -> str:
    ts_block = "\n".join(f"   * {x}" for x in physics["matched_ts"]) or "   * Tính theo đặc tính tiêu chuẩn."

    old_summary = "Chưa có dữ liệu cũ từ chip (người dùng đang thiết kế mới)."
    if old_chip_dsp:
        active_pre = [f"f{b['band']-1}:{b['f0']}Hz({b['gain_db']:+}dB)" for b in old_chip_dsp["pre_eq_bands"] if b["enable"]]
        active_out = [f"f{b['band']-1}:{b['f0']}Hz({b['gain_db']:+}dB)" for b in old_chip_dsp["out_eq_bands"] if b["enable"]]
        old_summary = (
            f"DAC0 Mode={old_chip_dsp['audio_module']['dac0_mode']}, "
            f"Pre-EQ đang bật: {active_pre or 'Trống'}, Out-EQ đang bật: {active_out or 'Trống'}, "
            f"DRC Mode={old_chip_dsp['drc']['mode']} TH={old_chip_dsp['drc']['thresholds_db']}, "
            f"MVBass={old_chip_dsp['mvbass']['enable']}({old_chip_dsp['mvbass']['intensity']}%), "
            f"Exciter={old_chip_dsp['exciter']['enable']}({old_chip_dsp['exciter']['wet']}%)."
        )

    return f"""Bạn là kỹ sư âm thanh DSP MVSilicon. Hãy phân tích và tạo cấu hình MỚI TỐT HƠN BẢN CŨ, tránh mọi lỗi méo/vỡ tiếng.
Trả về DUY NHẤT 1 chuỗi JSON hợp lệ (không thêm markdown ```json).

I. MẠCH & PHIÊN BẢN PHẦN MỀM ĐÍCH:
- Mạch: {profile['short_name']} | Phần mềm: {profile['exe_name']}
- Giới hạn tài liệu: {profile['manual_ref']}
- Hỗ trợ Floating-Point EQ: {profile['supports_float_eq']} | Hỗ trợ DRC 3-Band LR4: {profile['supports_3band_drc']}

II. CẤU HÌNH CŨ ĐANG LƯU TRÊN CHIP:
- {old_summary}
-> Yêu cầu: Hãy khắc phục điểm yếu của bản cũ và nâng cấp chất âm rõ rệt hơn.

III. THÔNG SỐ THÙNG, CỦ LOA & YÊU CẦU MỚI:
1. Thùng: Cao {cfg['height']}cm x Ngang {cfg['width']}cm x Sâu {cfg['depth']}cm | Thể tích: {cfg['volume']}L
   - Sóng đứng thùng (W/H/D): {physics['modes_hz']} Hz | Baffle Step: ~{physics['baffle_step_hz']} Hz
   - Kiểu thùng ({cfg['box_type']} - {cfg['box_subtype']}): {physics['box_note']}
2. Củ loa 3-Way: Treble {cfg['treble_driver']} ({cfg['treble_power']}W) | Mid {cfg['mid_driver']} ({cfg['mid_power']}W) | Bass {cfg['bass_driver']} ({cfg['bass_power']}W)
{ts_block}
3. Đảo kênh DAC0: {cfg['channel_mode']}
4. Yêu cầu chất âm mới: "{cfg['sound_goal']}"

IV. CẤU TRÚC JSON BẮT BUỘC:
{{
  "analysis": "Chỉ rõ điểm cần cải thiện so với bản cũ và chiến lược phối hợp các khối DSP cho {profile['short_name']} bằng tiếng Việt",
  "audio_module": {{
    "adc0_dc_blocker": 1, "adc0_fade_ms": 10,
    "dac0_left_db": 0.0, "dac0_right_db": 0.0,
    "dac0_dither": 1, "dac0_scramble": 1, "dac0_fade_ms": 10, "dac1_vol_db": 0.0
  }},
  "use_float_eq": {1 if profile['supports_float_eq'] else 0},
  "in_gain_db": -1.0,
  "out_gain_db": 0.0,
  "pre_eq_pregain_db": -1.0,
  "out_eq_pregain_db": -1.0,
  "pre_eq_bands": [
    {{"enable": 1, "type": 4, "f0": {physics['hpf_rec_hz']}, "q": 0.707, "gain_db": 0.0, "note": "HPF bảo vệ Bass"}}
  ],
  "out_eq_bands": [
    {{"enable": 1, "type": 0, "f0": 75, "q": 1.1, "gain_db": 2.0, "note": "Tăng lực trầm"}}
  ],
  "drc": {{
    "enable": 1, "mode": {4 if profile['supports_3band_drc'] else 2}, "cf_type": {3 if profile['supports_3band_drc'] else 1},
    "fc1": 240, "fc2": 3200,
    "thresholds_db": [-4.5, -3.5, -5.0, -2.5],
    "ratios": [12, 6, 10, 20],
    "attacks_ms": [5, 3, 2, 1],
    "releases_ms": [300, 200, 150, 250],
    "pregains_db": [0.0, 0.0, 0.0, 0.0]
  }},
  "low_level_comp": {{"enable": {1 if profile['supports_low_level_comp'] else 0}, "threshold_db": -60.0, "gain_db": 6.0, "attack_ms": 10, "release_ms": 500}},
  "mvbass": {{"enable": 1, "cutoff_hz": 70, "intensity": 20, "enhanced": 1}},
  "exciter": {{"enable": 1, "cutoff_hz": 3200, "dry": 100, "wet": 22}},
  "mv3d_plus": {{"enable": {1 if profile['supports_mv3d_plus'] else 0}, "intensity": 20}},
  "mv3d": {{"enable": {0 if profile['supports_mv3d_plus'] else 1}, "intensity": 20}},
  "stereo_widener": {{"enable": 0, "shaping": 1}},
  "noise_suppressor": {{"enable": 1, "threshold_db": -65.0, "ratio": 2, "attack_ms": 2, "release_ms": 150}},
  "phase_control": {{"enable": 0, "invert_180": 0}}
}}"""


def generate_offline_dsp(cfg: dict, physics: dict, profile: dict) -> dict:
    """Offline Acoustic Engine: sinh cấu hình DSP chuẩn xác theo từ khóa, âm học thùng & tong_hop_cac_hang_loa.md."""
    hpf_hz, xover_hz, out_eq = compute_dynamic_crossover(cfg, physics)
    ref = load_brand_frequency_reference()
    goal = (cfg.get("goal") or "").lower()
    hs = (cfg.get("house_sound") or "").lower()
    combo = f"{hs} {goal}"

    if any(k in combo for k in ("jbl", "sony", "anker", "lực", "mạnh")):
        ref_models = ["JBL Boombox 3 / PartyBox", "Sony ULT Field", "Anker Soundcore Boom 2"]
        ref_reason = "Nhấn gọn lực Bass (65-85Hz), siết Low Band DRC chặt hơn Mid."
    elif any(k in combo for k in ("harman", "hk", "b&o", "bang", "ngọt", "rõ lời")):
        ref_models = ["Harman Kardon Go + Play 3", "Bang & Olufsen Beosound A5"]
        ref_reason = "Giữ Mid sạch khỏi bass đục bằng LR4, dịu 3.5-5kHz, mở thoáng nhẹ >10kHz."
    elif any(k in combo for k in ("marshall", "bose", "nghe nhỏ", "ấm")):
        ref_models = ["Marshall Woburn III", "Bose SoundLink Max"]
        ref_reason = "Ưu tiên độ đầy nghe nhỏ (MVBass <=20%, Exciter <=15%), tắt khối 3D."
    elif any(k in combo for k in ("b&w", "bowers", "kef", "edifier", "hi-fi", "chi tiết")):
        ref_models = ["B&W Zeppelin Pro Edition", "KEF LSX II"]
        ref_reason = "Đáp tuyến cân bằng Hi-Fi, độ méo thấp, ít boost EQ."
    else:
        ref_models = ["Harman Kardon Go + Play 3", "Marshall Woburn III", "B&W Zeppelin Pro Edition"]
        ref_reason = "Tham chiếu chuẩn hệ 1.1 thùng ~12.6L."

    bass_g = -2.0 if any(k in goal for k in ("giảm bass", "bớt bass", "bớt trầm", "giảm trầm")) else (2.8 if any(k in goal for k in ("lực", "chắc", "trầm", "bass", "sâu")) else 2.0)
    mid_g = -1.5 if any(k in goal for k in ("giảm mid", "bớt mid", "bớt lời")) else (2.0 if any(k in goal for k in ("ngọt", "lời", "mid", "vocal", "ấm")) else 1.5)
    treble_g = -2.0 if any(k in goal for k in ("giảm treble", "bớt treble", "đỡ chói", "bớt chói")) else (2.2 if any(k in goal for k in ("sáng", "treble", "tơi", "chi tiết")) else 1.8)
    anti_clip = "vỡ" in goal or "clip" in goal

    is_t1 = profile.get("short_name") == "T1plus"
    sw_cut = min(240, max(130, int(physics.get("baffle_step_hz", 330) * 0.45)))
    import hashlib
    h = hashlib.md5(f"{goal}|{hs}|{profile['short_name']}".encode("utf-8")).digest()
    bass_f0 = (74 if is_t1 else 62) + (h[0] % 9 - 4)
    mid_f0 = (1700 if is_t1 else 1450) + (h[1] % 7 - 3) * 50
    tr_f0 = (11000 if is_t1 else 9500) + (h[2] % 5 - 2) * 500
    bass_g = round(bass_g + (h[3] % 5 - 2) * 0.15, 2)
    mid_g = round(mid_g + (h[4] % 5 - 2) * 0.15, 2)
    treble_g = round(treble_g + (h[5] % 5 - 2) * 0.15, 2)
    if not is_t1:
        treble_g = min(treble_g, 1.5)  # Bảo vệ Treble BMW 15W

    raw = {
        "analysis": (
            f"[Offline Acoustic Engine - {profile['short_name']}] "
            f"HPF {hpf_hz}Hz, X-Over LR4 {xover_hz}Hz | "
            f"Bass {bass_f0}Hz ({bass_g:+.1f}dB), Mid {mid_f0}Hz ({mid_g:+.1f}dB), Treble {tr_f0}Hz ({treble_g:+.1f}dB)"
            + (" | Siết Limiter chống vỡ tiếng" if anti_clip else "")
        ),
        "reference_used": ref["ok"],
        "reference_models": ref_models,
        "reference_reason": ref_reason,
        "pre_eq": [
            {"band": 0, "en": 1, "type": 0, "f0": sw_cut, "q": 3.5, "gain": -2.5, "note": f"Cắt đỉnh ù thùng/baffle ({sw_cut}Hz)"},
            {"band": 1, "en": 1, "type": 0, "f0": bass_f0, "q": 1.1, "gain": bass_g, "note": f"Lực Sub-Bass ({bass_f0}Hz)"},
            {"band": 2, "en": 1, "type": 0, "f0": mid_f0, "q": 1.2, "gain": mid_g, "note": f"Ngọt rõ lời Mid ({mid_f0}Hz)"},
            {"band": 3, "en": 1, "type": 2, "f0": tr_f0, "q": 0.9, "gain": treble_g, "note": f"Treble sáng tơi ({tr_f0}Hz)"},
        ],
        "out_eq": out_eq,
    }
    res = validate_and_sanitize_dsp(raw, cfg, physics, profile)
    res["reference_used"] = ref["ok"]
    res["reference_models"] = ref_models
    res["reference_reason"] = ref_reason
    res["ref_meta"] = {"size_kb": ref["size_kb"], "mtime_str": ref["mtime_str"], "error": ref["error"]}
    def _pad10(items):
        out = []
        for i in range(10):
            if i < len(items):
                b = items[i]
                out.append({"band": i + 1, "enable": bool(b.get("en", 1)), "type": int(b.get("type", 0)), "f0": int(b.get("f0", 1000)), "q": float(b.get("q", 0.707)), "gain_db": float(b.get("gain", 0.0)), "note": b.get("note", "")})
            else:
                out.append({"band": i + 1, "enable": False, "type": 0, "f0": 1000, "q": 0.707, "gain_db": 0.0, "note": ""})
        return out
    res["pre_eq_bands"] = _pad10(raw["pre_eq"])
    res["out_eq_bands"] = _pad10(raw["out_eq"])
    return res


def _extract_json_object(text: str) -> dict:
    start = text.find("{")
    if start == -1:
        raise ValueError(f"AI không trả về đúng định dạng JSON:\n{text[:300]}")
    depth = 0
    in_str = False
    esc = False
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
    raise ValueError(f"JSON bị cắt cụt không đóng ngoặc:\n{text[:300]}")


def build_dsp_module_inventory(dsp: dict | None, profile: dict, chip_connected: bool) -> list[dict]:
    """Tạo DSP Configuration Inventory đầy đủ 16 module theo phần cứng T1plus / NS140ver2."""
    is_ns140 = profile.get("short_name") == "NS140ver2"
    am = (dsp or {}).get("audio_module", {})
    pre_cnt = sum(1 for b in (dsp or {}).get("pre_eq", []) if b.get("en"))
    out_cnt = sum(1 for b in (dsp or {}).get("out_eq", []) if b.get("en"))
    specs = [
        ("0xA7", "Pre-EQ", True, "ACTIVE" if pre_cnt else "DISABLED", f"{pre_cnt} bands bật", "NEEDS_CONFIGURATION" if pre_cnt == 0 else "KEEP_UNCHANGED", "Tối đa 3-5 băng hiệu quả"),
        ("0xA8", "Out-EQ / Crossover", True, "ACTIVE" if out_cnt else "DISABLED", f"{out_cnt} bands bật", "NEEDS_CONFIGURATION" if out_cnt == 0 else "KEEP_UNCHANGED", "Phân tần LR4 theo 1.0/1.1/2.0"),
        ("0xA4", "3-Band DRC + Limiter", True, "ACTIVE", "fc1=180Hz, fc2=2500Hz", "KEEP_UNCHANGED", "Bảo vệ quá tải & chống vỡ tiếng"),
        ("0x81", "Noise Suppressor", True, "ACTIVE", "Thresh -72dB, Ratio 3.0", "KEEP_UNCHANGED", "Triệt nhiễu nền Class D"),
        ("0x99", "MVBass", True, "DISABLED", "Cutoff 85Hz, Int 15%", "KEEP_UNCHANGED", "Không tự bật nếu đang tắt"),
        ("0x9E", "Harmonic Exciter", True, "DISABLED", f"Min {profile.get('exciter_min_hz', 300)}Hz", "KEEP_UNCHANGED", "Không tự bật nếu đang tắt"),
        ("0x04", "ADC / PGA / DC Blocker", True, "ACTIVE" if chip_connected else "UNKNOWN", f"DAC0={am.get('dac0_mode', 'UNKNOWN')}", "KEEP_UNCHANGED", "Chỉ đọc xác minh từ chip"),
        ("0xB1", "DAC0 Output Routing", True, "ACTIVE" if chip_connected else "UNKNOWN", f"Mode={am.get('dac0_mode', 'UNKNOWN')}", "KEEP_UNCHANGED", "Đồng bộ Kênh 1-2 / 2-1"),
        ("0x09/0A", "Left / Right Volume", True, "ACTIVE" if chip_connected else "UNKNOWN", "Q3.12", "KEEP_UNCHANGED", "Giữ nguyên mức âm lượng"),
        ("0x9F", "Phase Control", True, "DISABLED", "0°", "KEEP_UNCHANGED", "Không đổi pha khi chưa đo"),
        ("0x97", "MV3D", True, "DISABLED", "Off", "KEEP_UNCHANGED", "Tắt để tiết kiệm MIPS"),
        ("0x98", "MV3D Plus", is_ns140, "DISABLED" if is_ns140 else "UNSUPPORTED", "Off", "KEEP_UNCHANGED" if is_ns140 else "BLOCKED", "Chỉ hỗ trợ trên NS140ver2"),
        ("0x9C", "Stereo Widener", is_ns140, "DISABLED" if is_ns140 else "UNSUPPORTED", "Off", "KEEP_UNCHANGED" if is_ns140 else "BLOCKED", "Chỉ hỗ trợ trên NS140ver2"),
        ("0x92", "Low Level Comp", is_ns140, "DISABLED" if is_ns140 else "UNSUPPORTED", "Off", "KEEP_UNCHANGED" if is_ns140 else "BLOCKED", "Chỉ hỗ trợ trên NS140ver2"),
        ("0xA2/A3", "Dynamic EQ", is_ns140, "DISABLED" if is_ns140 else "UNSUPPORTED", "Off", "KEEP_UNCHANGED" if is_ns140 else "BLOCKED", "Chỉ hỗ trợ trên NS140ver2"),
        ("0xBD-C0", "In-Gains", is_ns140, "ACTIVE" if (is_ns140 and chip_connected) else ("UNKNOWN" if is_ns140 else "UNSUPPORTED"), "Q3.12", "KEEP_UNCHANGED" if is_ns140 else "BLOCKED", "Chỉ hỗ trợ trên NS140ver2"),
    ]
    return [
        {
            "reg": reg, "name": name, "hw_support": "SUPPORTED" if sup else "UNSUPPORTED",
            "status": st, "current": cur, "decision": dec, "reason": rsn,
        }
        for reg, name, sup, st, cur, dec, rsn in specs
    ]


_BRAND_REF_CACHE = {"mtime": None, "data": None}
_KNOWN_BRANDS = [
    "JBL", "Harman Kardon", "Marshall", "Bang & Olufsen", "Sony", "Bose",
    "Klipsch", "Bowers & Wilkins", "Devialet", "KEF", "Edifier", "Anker Soundcore", "Sonos",
]


def load_brand_frequency_reference() -> dict:
    """Đọc động tong_hop_cac_hang_loa.md (cache theo mtime) làm tham chiếu Target Curve & DRC."""
    from pathlib import Path
    ref_path = Path(__file__).resolve().parent / "tong_hop_cac_hang_loa.md"
    if not ref_path.is_file():
        return {"ok": False, "text": "", "size_kb": 0.0, "mtime_str": "", "brands": [], "error": f"Không tìm thấy {ref_path.name}"}
    try:
        st = ref_path.stat()
        if _BRAND_REF_CACHE["mtime"] == st.st_mtime and _BRAND_REF_CACHE["data"] is not None:
            return _BRAND_REF_CACHE["data"]
        try:
            text = ref_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            text = ref_path.read_text(encoding="utf-8-sig")
        brands = [b for b in _KNOWN_BRANDS if b.lower() in text.lower()]
        data = {
            "ok": True,
            "text": text,
            "size_kb": round(st.st_size / 1024.0, 2),
            "mtime_str": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime)),
            "brands": brands,
            "error": "",
        }
        _BRAND_REF_CACHE["mtime"] = st.st_mtime
        _BRAND_REF_CACHE["data"] = data
        return data
    except Exception as e:
        return {"ok": False, "text": "", "size_kb": 0.0, "mtime_str": "", "brands": [], "error": str(e)}


def compute_dynamic_crossover(cfg: dict, physics: dict) -> tuple[int, int, list[dict]]:
    """Tính động HPF bảo vệ đáy & X-Over LR4 (Q=0.707) cho Out-EQ 0xA8 theo 1.0 / 1.1 / 2.0."""
    hpf_hz = 50 if float(physics.get("vol_l", 12.6)) >= 10.0 else 55
    xover_hz = 200
    mode = cfg.get("play_mode", "1.1")
    if mode in ("1.0", "2.0"):
        out_eq = [
            {"band": 0, "en": 1, "type": 4, "f0": hpf_hz, "q": 0.707, "gain": 0.0, "note": f"HPF LR4 bảo vệ ({mode} - {hpf_hz}Hz)"},
        ]
    else:
        out_eq = [
            {"band": 0, "en": 1, "type": 4, "f0": hpf_hz, "q": 0.707, "gain": 0.0, "note": f"HPF LR4 bảo vệ Sub ({hpf_hz}Hz)"},
            {"band": 1, "en": 1, "type": 3, "f0": xover_hz, "q": 0.707, "gain": 0.0, "note": f"LPF LR4 cắt Sub ({xover_hz}Hz)"},
            {"band": 2, "en": 1, "type": 4, "f0": xover_hz, "q": 0.707, "gain": 0.0, "note": f"HPF LR4 Mid+Treble ({xover_hz}Hz)"},
        ]
    return hpf_hz, xover_hz, out_eq


GEMINI_PROFILE_DIR = os.path.join(APP_DIR, "gemini_profile")


def call_gemini_web_playwright(prompt: str) -> dict:
    """Gọi Gemini Pro qua Playwright persistent context (./gemini_profile) trên thread riêng."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise RuntimeError(f"Chưa cài playwright (pip install playwright && playwright install chromium): {e}")

    os.makedirs(GEMINI_PROFILE_DIR, exist_ok=True)
    with sync_playwright() as p:
        try:
            ctx = p.chromium.launch_persistent_context(
                GEMINI_PROFILE_DIR, headless=True, channel="chrome",
                ignore_default_args=["--enable-automation"],
                args=["--disable-blink-features=AutomationControlled"],
            )
        except Exception:
            ctx = p.chromium.launch_persistent_context(
                GEMINI_PROFILE_DIR, headless=True,
                ignore_default_args=["--enable-automation"],
                args=["--disable-blink-features=AutomationControlled"],
            )
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto("https://gemini.google.com/app", wait_until="domcontentloaded", timeout=30000)
            if "accounts.google.com" in page.url:
                raise RuntimeError("Chưa đăng nhập Google. Vui lòng bấm 'Đăng nhập Gemini Web' trước.")
            editor = page.locator("div[contenteditable='true']").first
            editor.wait_for(state="visible", timeout=20000)
            prev_cnt = page.locator("model-response").count()
            editor.click()
            page.keyboard.insert_text(prompt)
            time.sleep(0.3)
            page.keyboard.press("Enter")
            for _ in range(90):
                if page.locator("model-response").count() > prev_cnt:
                    break
                time.sleep(0.5)
            last_txt = ""
            stable_cnt = 0
            for _ in range(60):
                time.sleep(1.0)
                cur_txt = page.locator("model-response").last.inner_text()
                if cur_txt and cur_txt == last_txt and "}" in cur_txt:
                    stable_cnt += 1
                    if stable_cnt >= 3:
                        break
                else:
                    stable_cnt = 0
                last_txt = cur_txt
            resp_text = last_txt or page.locator("model-response").last.inner_text()
            return _extract_json_object(resp_text)
        finally:
            ctx.close()


def call_ai_api(provider: str, api_key: str, model_name: str, prompt: str) -> dict:
    if not api_key.strip():
        raise ValueError("Vui lòng nhập API Key trước khi chạy phân tích.")

    sess = requests.Session()
    retry_codes = {429, 502, 503, 504}
    last_err = None

    for attempt in range(2):
        try:
            if provider == "Codex (codex.fosta.app)":
                host = ".".join(["codex", "fosta", "app"])
                url = f"https://{host}/v1/chat/completions"
                headers = {"Authorization": f"Bearer {api_key.strip()}", "Content-Type": "application/json"}
                payload = {"model": model_name, "messages": [{"role": "user", "content": prompt}], "temperature": 0.2}
                resp = sess.post(url, headers=headers, json=payload, timeout=(6, 25))
                if resp.status_code in retry_codes and attempt == 0:
                    time.sleep(1.2)
                    continue
                resp.raise_for_status()
                text = resp.json()["choices"][0]["message"]["content"]
            else:
                host = ".".join(["generativelanguage", "googleapis", "com"])
                url = f"https://{host}/v1beta/models/{model_name}:generateContent"
                headers = {"x-goog-api-key": api_key.strip(), "Content-Type": "application/json"}
                payload = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.2}}
                resp = sess.post(url, headers=headers, json=payload, timeout=(6, 25))
                if resp.status_code in retry_codes and attempt == 0:
                    time.sleep(1.2)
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


# ==============================================================================
# 6. GIAO DIỆN TKINTER (TỰ NHẬN DIỆN T1PLUS / NS140VER2 THEO FIRMWARE)
# ==============================================================================
class MVSiliconAITunerApp:
    FILTER_NAMES = {0: "Peaking", 1: "LowShelf", 2: "HighShelf", 3: "LowPass", 4: "HighPass", 5: "BandPass", 6: "Notch", 7: "LP-1st", 8: "HP-1st"}
    DRC_MODES = {0: "Full Band", 1: "2-Band", 2: "2-Band+Full", 3: "3-Band", 4: "3-Band+Full"}
    DRC_CF = {1: "Butterworth B1", 2: "LR2", 3: "LR4", 4: "Q4"}
    DAC_MODES = {0: "Stereo (L, R)", 1: "Stereo Đảo (R, L)", 2: "Mono1 Đồng pha", 3: "Mono2 Ngược pha"}
    SCRAMBLE_NAMES = {0: "Off", 1: "DWA", 2: "Random DWA", 3: "POS/NEG Sep"}

    DEFAULT_API_KEYS = {
        "Codex (codex.fosta.app)": os.environ.get("CODEX_API_KEY", ""),
        "Gemini API": os.environ.get("GEMINI_API_KEY", ""),
        "Gemini Pro (Trình duyệt)": "",
    }

    THEME = {
        "rail_bg": "#6D5BD0",
        "rail_hover": "#7E6CE0",
        "rail_active": "#5A47C2",
        "sidebar_bg": "#232234",
        "workspace_bg": "#191825",
        "card_bg": "#242333",
        "card_inner": "#2E2D42",
        "card_border": "#3B3A54",
        "accent": "#735BF2",
        "accent_hover": "#8570F5",
        "success": "#22C55E",
        "warning": "#F59E0B",
        "error": "#EF4444",
        "text": "#F8FAFC",
        "muted": "#8E8EA0",
        "dim": "#64748B",
        "pill_track": "#323146",
    }

    @staticmethod
    def _draw_rounded_rect(canvas: tk.Canvas, x1: float, y1: float, x2: float, y2: float, r: float, **kwargs):
        r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
        pts = [
            x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
            x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
            x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
        ]
        return canvas.create_polygon(pts, smooth=True, **kwargs)

    def _make_rounded_card(self, parent, bg: str, border: str | None = None, radius: int = 14, pad: int = 10):
        outer_bg = parent.cget("bg") if isinstance(parent, (tk.Tk, tk.Frame, tk.Canvas)) else self.THEME["workspace_bg"]
        cv = tk.Canvas(parent, bg=outer_bg, highlightthickness=0, bd=0)
        body = tk.Frame(cv, bg=bg)
        win_id = cv.create_window(pad, pad, window=body, anchor="nw")

        def _redraw(_evt=None):
            w = max(cv.winfo_width(), 40)
            h = max(body.winfo_reqheight() + pad * 2, 40)
            if cv.winfo_height() != h:
                cv.configure(height=h)
            cv.delete("card_bg")
            self._draw_rounded_rect(
                cv, 1, 1, w - 1, h - 1, radius,
                fill=bg, outline=border or bg, width=1, tags="card_bg"
            )
            cv.tag_lower("card_bg")
            cv.itemconfigure(win_id, width=max(w - pad * 2, 10))

        cv.bind("<Configure>", _redraw)
        body.bind("<Configure>", _redraw)
        return cv, body

    def _update_pill_progress(self, pct: float, text: str):
        if not hasattr(self, "pill_canvas"):
            return
        cv = self.pill_canvas
        w = max(cv.winfo_width(), 200)
        h = 34
        cv.delete("all")
        self._draw_rounded_rect(cv, 0, 0, w, h, 17, fill=self.THEME["pill_track"], outline="")
        fill_w = max(34 if pct > 0 else 0, int(w * max(0.0, min(100.0, pct)) / 100.0))
        if fill_w > 0:
            self._draw_rounded_rect(cv, 0, 0, fill_w, h, 17, fill=self.THEME["accent"], outline="")
        cv.create_text(w // 2, h // 2, text=text, fill=self.THEME["text"], font=("Segoe UI", 9, "bold"))

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("ANX MVSilicon AI DSP Tuner Pro (Auto-Detect T1plus / NS140ver2 by FW)")
        self.root.geometry("1330x890")

        self.original_chip_dsp = None
        self.current_dsp = None
        self.current_fw_info = None
        self.is_ai_proposed = False
        self.is_confirmed = False
        self.has_tested_on_ram = False

        self.last_backup_path = None
        self.original_raw_frames = {}
        self.var_ab_mode = tk.StringVar(value="B")
        self.is_busy = False
        self.board_connected = False
        self.detected_hid_path = None
        self._hid_use_get_report = False
        self.last_ai_dsp = None
        self.ui_bridge = None
        self.stop_detect = False
        self.log_enabled = tk.BooleanVar(value=True)
        os.makedirs(BACKUP_DIR, exist_ok=True)

        self._build_ui()
        self._on_profile_change()
        self._update_workflow_buttons()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        threading.Thread(target=self._auto_detect_loop, daemon=True).start()

    def _on_close(self):
        self.stop_detect = True
        self.root.destroy()

    def _get_profile(self) -> dict:
        return BOARD_PROFILES[self.var_profile.get()]

    def _sync_ui_bridge_state(self):
        if self.ui_bridge is not None:
            try:
                self.ui_bridge._push_js(f"onBackendState({json.dumps(self.ui_bridge._collect_state())});")
            except Exception:
                pass

    def _set_ui_busy(self, busy: bool, status_text: str | None = None):
        self.is_busy = busy
        state = "disabled" if busy else "normal"
        self.root.config(cursor="wait" if busy else "")

        def _toggle(widget):
            for child in widget.winfo_children():
                cls = child.winfo_class()
                if cls in ("TButton", "TEntry", "TRadiobutton", "TCheckbutton", "Text", "Button", "Entry", "Radiobutton", "Checkbutton"):
                    try:
                        child.configure(state=state)
                    except tk.TclError:
                        pass
                elif cls == "TCombobox":
                    try:
                        if busy:
                            child.configure(state="disabled")
                        elif child in (self.cb_profile, self.cb_type, self.cb_sub, self.cb_prov, self.cb_conn):
                            child.configure(state="readonly")
                        else:
                            child.configure(state="normal")
                    except tk.TclError:
                        pass
                _toggle(child)

        _toggle(self.root)
        if not busy:
            self._update_workflow_buttons()
        if status_text:
            self.lbl_ai_summary.config(text=status_text)
        self.root.update_idletasks()
        self._sync_ui_bridge_state()

    def _update_workflow_buttons(self):
        if self.is_busy:
            return
        conn = self.board_connected
        self.btn_bind_fw.configure(state="normal" if (conn and self.current_fw_info) else "disabled")
        self.btn_confirm.configure(state="normal" if (self.is_ai_proposed and not self.is_confirmed) else "disabled")
        self.btn_test_ram.configure(state="normal" if (self.is_confirmed and conn) else "disabled")
        self.btn_save_ini.configure(state="normal" if self.is_confirmed else "disabled")
        self.btn_save_flash.configure(state="normal" if (self.is_confirmed and conn and self.has_tested_on_ram) else "disabled")
        self.btn_sync_chip.configure(state="normal" if conn else "disabled")
        self.btn_backup.configure(state="normal" if conn else "disabled")
        self.btn_restore.configure(state="normal" if conn else "disabled")
        self.btn_export_chip_ini.configure(state="normal" if self.original_chip_dsp else "disabled")
        ab_ready = bool(conn and self.is_confirmed and self.has_tested_on_ram and (self.original_raw_frames or self.last_backup_path))
        ab_state = "normal" if ab_ready else "disabled"
        self.rb_ab_a.configure(state=ab_state)
        self.rb_ab_b.configure(state=ab_state)
        self.btn_cpu.configure(state="normal" if conn else "disabled")

    def _setup_dark_theme(self):
        t = self.THEME
        self.root.configure(bg=t["workspace_bg"])
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(".", background=t["card_bg"], foreground=t["text"], font=("Segoe UI", 9))
        style.configure("TFrame", background=t["card_bg"])
        style.configure("Dark.TFrame", background=t["workspace_bg"])
        style.configure("Inner.TFrame", background=t["card_inner"])
        style.configure("TLabel", background=t["card_bg"], foreground=t["text"])
        style.configure("Inner.TLabel", background=t["card_inner"], foreground=t["text"])
        style.configure("Muted.TLabel", background=t["card_inner"], foreground=t["muted"], font=("Segoe UI", 8, "bold"))

        style.configure("TButton", background=t["card_inner"], foreground=t["text"], borderwidth=0, padding=(10, 5), font=("Segoe UI", 9, "bold"))
        style.map("TButton", background=[("active", t["card_border"]), ("disabled", "#1F1E2E")], foreground=[("disabled", t["dim"])])

        style.configure("Accent.TButton", background=t["accent"], foreground=t["text"], borderwidth=0, padding=(12, 6), font=("Segoe UI", 9, "bold"))
        style.map("Accent.TButton", background=[("active", t["accent_hover"]), ("disabled", "#323146")], foreground=[("disabled", t["dim"])])

        style.configure("TEntry", fieldbackground=t["workspace_bg"], foreground=t["text"], insertcolor=t["text"], bordercolor=t["card_border"], lightcolor=t["accent"], darkcolor=t["card_border"])
        style.configure("TCombobox", fieldbackground=t["workspace_bg"], background=t["card_inner"], foreground=t["text"], arrowcolor=t["text"], bordercolor=t["card_border"])
        style.map("TCombobox", fieldbackground=[("readonly", t["workspace_bg"])], selectbackground=[("readonly", t["accent"])], selectforeground=[("readonly", t["text"])])

        style.configure("TRadiobutton", background=t["card_inner"], foreground=t["text"], indicatorcolor=t["accent"])
        style.map("TRadiobutton", background=[("active", t["card_inner"])])
        style.configure("Card.TRadiobutton", background=t["card_bg"], foreground=t["text"], indicatorcolor=t["accent"])
        style.map("Card.TRadiobutton", background=[("active", t["card_bg"])])
        style.configure("TCheckbutton", background=t["card_bg"], foreground=t["text"])

        style.configure("TNotebook", background=t["card_bg"], borderwidth=0)
        style.configure("TNotebook.Tab", background=t["card_inner"], foreground=t["muted"], padding=(12, 6), borderwidth=0, font=("Segoe UI", 9, "bold"))
        style.map("TNotebook.Tab", background=[("selected", t["accent"])], foreground=[("selected", t["text"])])

        style.configure("Treeview", background=t["card_bg"], fieldbackground=t["card_bg"], foreground=t["text"], rowheight=30, borderwidth=0, relief="flat", font=("Segoe UI", 10))
        style.configure("Treeview.Heading", background=t["card_inner"], foreground=t["muted"], borderwidth=0, relief="flat", font=("Segoe UI", 9, "bold"))
        style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        style.map("Treeview", background=[("selected", t["card_border"])], foreground=[("selected", t["text"])])

    def _build_ui(self):
        self.var_profile=tk.StringVar(value=PROFILE_NS140)
        self.cb_profile=ttk.Combobox(self.root,textvariable=self.var_profile,state='readonly',values=list(BOARD_PROFILES.keys()))
        self.btn_bind_fw=ttk.Button(self.root)
        self.lbl_profile_info=tk.Label(self.root,text='')
        self.var_h,self.var_w=tk.StringVar(value='20'),tk.StringVar(value='35')
        self.var_d,self.var_vol=tk.StringVar(value='18'),tk.StringVar(value='12.60')
        self.var_box_type,self.var_box_sub=tk.StringVar(value='Thông hơi'),tk.StringVar(value='Thông hơi in3D')
        self.cb_type=ttk.Combobox(self.root,textvariable=self.var_box_type,state='readonly')
        self.cb_sub=ttk.Combobox(self.root,textvariable=self.var_box_sub,state='readonly')
        self.var_tr_name,self.var_tr_w=tk.StringVar(value='Treble Dome 4 Ohm'),tk.StringVar(value='40')
        self.var_md_name,self.var_md_w=tk.StringVar(value='Pioneer 6 Ohm'),tk.StringVar(value='75')
        self.var_bs_name,self.var_bs_w=tk.StringVar(value='Bombox 4'),tk.StringVar(value='65')
        self.var_ch=tk.StringVar(value='Kênh 1-2')
        self.lbl_ch_chip=tk.Label(self.root,text='')
        self.txt_goal=tk.Text(self.root,height=4)
        self.var_provider=tk.StringVar(value='Codex (codex.fosta.app)')
        self.var_model=tk.StringVar(value='gpt-6.2-sol')
        self.var_apikey=tk.StringVar(value=self.DEFAULT_API_KEYS['Codex (codex.fosta.app)'])
        self.cb_prov=ttk.Combobox(self.root,textvariable=self.var_provider,state='readonly')
        self.cb_model=ttk.Combobox(self.root,textvariable=self.var_model)
        self.lbl_status=tk.Label(self.root,text='')
        self.lbl_detect=tk.Label(self.root,text='')
        self.lbl_ai_summary=tk.Label(self.root,text='')
        self.lbl_ab_status=tk.Label(self.root,text='')
        self.var_conn,self.var_port=tk.StringVar(value='USB HID'),tk.StringVar(value='')
        self.cb_conn=ttk.Combobox(self.root,textvariable=self.var_conn,state='readonly')
        self.cb_port=ttk.Combobox(self.root,textvariable=self.var_port)
        self.rb_ab_a=ttk.Button(self.root)
        self.rb_ab_b=ttk.Button(self.root)
        self.btn_sync_chip=ttk.Button(self.root)
        self.btn_cpu=ttk.Button(self.root)
        self.btn_backup=ttk.Button(self.root)
        self.btn_restore=ttk.Button(self.root)
        self.btn_export_chip_ini=ttk.Button(self.root)
        self.btn_confirm=ttk.Button(self.root)
        self.btn_test_ram=ttk.Button(self.root)
        self.btn_save_ini=ttk.Button(self.root)
        self.btn_save_flash=ttk.Button(self.root)
        self.main_tabs=ttk.Notebook(self.root)
        self.nb_eff=ttk.Notebook(self.root)
        self.tree_am=ttk.Treeview(self.root,columns=('addr','mod','param','val','desc'),show='headings')
        self.tree_pre=self._create_eq_tree(self.root)
        self.tree_out=self._create_eq_tree(self.root)
        self.tree_ext=ttk.Treeview(self.root,columns=('addr','block','state','params'),show='headings')
        self.txt_log=tk.Text(self.root)
        self.var_raw_cmd=tk.StringVar(value='A5 5A 00 00 16')

    def _highlight_rail_btn(self, active_idx: int):
        for i, b in enumerate(self._rail_btns):
            if i == active_idx:
                b.configure(fg_color="#FFFFFF", text_color=self.THEME["rail_bg"])
            else:
                b.configure(fg_color="transparent", text_color="#FFFFFF")

    def _select_rail_tab(self, btn_idx: int, main_idx: int, eff_idx: int | None):
        self._highlight_rail_btn(btn_idx)
        self.main_tabs.select(main_idx)
        if eff_idx is not None and hasattr(self, "nb_eff"):
            self.nb_eff.select(eff_idx)

    def _create_eq_tree(self, parent) -> ttk.Treeview:
        cols = ("band", "en", "type", "f0", "q", "gain", "note")
        tree = ttk.Treeview(parent, columns=cols, show="headings", height=12)
        for c, h, w in [("band", "Band", 42), ("en", "Bật", 38), ("type", "Loại lọc", 75), ("f0", "f0 (Hz)", 60), ("q", "Q", 50), ("gain", "Gain (dB)", 68), ("note", "Ghi chú", 220)]:
            tree.heading(c, text=h)
            tree.column(c, width=w, anchor=tk.CENTER if c != "note" else tk.W)
        tree.pack(fill=tk.BOTH, expand=True)
        return tree

    def _on_profile_change(self, _evt=None, reason: str | None = None):
        prof = self._get_profile()
        prefix = f"[{reason}] " if reason else ""
        self.lbl_profile_info.config(text=f"{prefix}Chuẩn: {prof['manual_ref']}")
        self.is_ai_proposed = False
        self.is_confirmed = False
        self.has_tested_on_ram = False
        self._update_workflow_buttons()
        self._log(f"Hồ sơ mạch hiện tại: {prof['short_name']} ({prof['exe_name']})" + (f" | {reason}" if reason else ""))

    def _bind_current_fw(self):
        if not self.current_fw_info:
            return
        prof_key = self.var_profile.get()
        sig_id = save_board_signature(self.current_fw_info, prof_key)
        self._log(f"ĐÃ GHI NHỚ CHỮ KÝ FW: {sig_id} => {prof_key}")
        messagebox.showinfo(
            "Đã ghi nhớ Firmware",
            f"Từ lần sau khi cắm loa có Firmware:\n{sig_id}\n\nTool sẽ tự động chọn:\n{prof_key}"
        )

    # --- AUTO-DETECT MẠCH & TỰ CHỌN PROFILE THEO FIRMWARE ---
    def _probe_mvsilicon_device(self) -> dict | None:
        probe_pkt = MVSiliconProtocol.cmd_query(MVSiliconProtocol.CTRL_FW_INFO)
        if hid:
            try:
                for d in hid.enumerate():
                    prod = (d.get("product_string") or "").upper()
                    upage = d.get("usage_page") or 0
                    usage = d.get("usage") or 0
                    vid = d.get("vendor_id") or 0
                    is_mv_hid = (
                        (upage == 0xFF00 and usage == 0x55AA)
                        or (vid in (0x10D6, 0x8888) and upage >= 0xFF00)
                        or any(k in prod for k in ("MV", "AUDIO", "DSP", "VIET", "NATURE"))
                    )
                    if is_mv_hid:
                        dev = hid.device()
                        try:
                            dev.open_path(d["path"])
                            dev.write(b"\x00" + probe_pkt.ljust(256, b"\x00"))
                            time.sleep(0.025)
                            resp = b""
                            if self._hid_use_get_report:
                                try:
                                    resp = bytes(dev.get_input_report(0, 257))
                                except Exception:
                                    pass
                            else:
                                resp = bytes(dev.read(257, timeout_ms=40))
                                if not MVSiliconProtocol.extract_valid_frame(resp, MVSiliconProtocol.CTRL_FW_INFO):
                                    try:
                                        resp = bytes(dev.get_input_report(0, 257))
                                        if MVSiliconProtocol.extract_valid_frame(resp, MVSiliconProtocol.CTRL_FW_INFO):
                                            self._hid_use_get_report = True
                                    except Exception:
                                        pass
                            fw = MVSiliconProtocol.parse_fw_info(MVSiliconProtocol.extract_valid_frame(resp, MVSiliconProtocol.CTRL_FW_INFO))
                            if fw:
                                return {"mode": "USB HID", "port": d.get("product_string") or "USB-HID", "hid_path": d["path"], "fw": fw}
                        except Exception:
                            pass
                        finally:
                            try:
                                dev.close()
                            except Exception:
                                pass
            except Exception:
                pass

        if serial:
            ports = [p.device for p in serial.tools.list_ports.comports()]
            self.root.after(0, lambda ps=ports: self.cb_port.configure(values=ps))
            for port in ports:
                try:
                    with serial.Serial(port, 115200, timeout=0.18) as ser:
                        ser.reset_input_buffer()
                        ser.write(probe_pkt)
                        time.sleep(0.05)
                        resp = ser.read(64)
                        fw = MVSiliconProtocol.parse_fw_info(MVSiliconProtocol.extract_valid_frame(resp, MVSiliconProtocol.CTRL_FW_INFO))
                        if fw:
                            return {"mode": "UART (COM)", "port": port, "hid_path": None, "fw": fw}
                except Exception:
                    continue
        return None

    def _auto_detect_loop(self):
        while not self.stop_detect:
            if not self.is_busy:
                found = self._probe_mvsilicon_device()
                self.root.after(0, lambda res=found: self._on_detect_result(res))
            time.sleep(3.0)

    def _trigger_detect_once(self):
        if self.is_busy:
            return
        self.lbl_detect.config(text="🟡 Đang dò cổng USB HID / UART MVSilicon...", foreground="#B45309")
        self._sync_ui_bridge_state()
        threading.Thread(target=lambda: self.root.after(0, lambda r=self._probe_mvsilicon_device(): self._on_detect_result(r)), daemon=True).start()

    def _on_detect_result(self, found: dict | None):
        if self.is_busy:
            return
        if found:
            was_connected = self.board_connected
            fw = found["fw"]
            fw_changed = (self.current_fw_info != fw)

            self.board_connected = True
            self.current_fw_info = fw
            self.detected_hid_path = found["hid_path"]
            self.var_conn.set(found["mode"])
            if found["mode"] == "UART (COM)":
                self.var_port.set(found["port"])

            # TỰ ĐỘNG NHẬN DIỆN T1PLUS HAY NS140VER2 DỰA VÀO FIRMWARE
            if not was_connected or fw_changed:
                detected_profile, reason = detect_profile_by_firmware(fw)
                self.var_profile.set(detected_profile)
                self._on_profile_change(reason=reason)
                short = BOARD_PROFILES[detected_profile]["short_name"]
                msg = f"🟢 ĐÃ NHẬN DIỆN [{short}]: {found['mode']} ({found['port']}) | FW v{fw['fw_ver']} | Lib v{fw['lib_ver']}"
                self.lbl_detect.config(text=msg, foreground="#15803D")
                self._log(f"PHÁT HIỆN THIẾT BỊ: {msg} -> {reason}")
                self._sync_ui_bridge_state()
                self._sync_from_chip()
                return
        else:
            if self.board_connected:
                self._log("CẢNH BÁO: Mạch loa đã ngắt kết nối.")
            self.board_connected = False
            self.current_fw_info = None
            self.detected_hid_path = None
            self._hid_use_get_report = False
            self.has_tested_on_ram = False
            self.lbl_detect.config(text="🔴 Chưa phát hiện loa MVSilicon (Cắm cáp & đóng ACPWorkbench.exe)", foreground="#DC2626")
            self.lbl_ch_chip.config(text="Trạng thái trên chip: Đã ngắt kết nối", foreground="#6B7280")
        self._update_workflow_buttons()
        self._sync_ui_bridge_state()

    def _sync_from_chip(self):
        if not self.board_connected or self.is_busy:
            return
        prof = self._get_profile()
        self._set_ui_busy(True, f"⏳ Đang đọc cấu hình cũ đang lưu trên chip ({prof['short_name']})...")
        threading.Thread(target=self._sync_from_chip_worker, args=(prof,), daemon=True).start()

    def _sync_from_chip_worker(self, prof: dict):
        try:
            ctrls = prof["backup_ctrls"]
            pkts = [MVSiliconProtocol.cmd_query(c) for c in ctrls]
            raw_resps = self._exchange_packets(pkts, read_size=256)
            frames = {}
            for c, raw in zip(ctrls, raw_resps):
                fr = MVSiliconProtocol.extract_valid_frame(raw, c)
                if fr:
                    frames[c] = fr
            snapshot = MVSiliconProtocol.parse_chip_snapshot(frames)
            frames_hex = {f"0x{c:02X}": fr.hex(" ").upper() for c, fr in frames.items()}
            self.root.after(0, lambda snap=snapshot, fh=frames_hex: self._on_sync_chip_success(snap, fh))
        except Exception as e:
            err_msg = str(e)
            self.root.after(0, lambda m=err_msg: self._on_sync_chip_error(m))

    def _on_sync_chip_success(self, snapshot: dict, frames_hex: dict | None = None):
        self.original_chip_dsp = snapshot
        if frames_hex:
            self.original_raw_frames = frames_hex
        self.current_dsp = snapshot
        self.is_ai_proposed = False
        self.is_confirmed = False
        self.has_tested_on_ram = False

        dac0_mode = snapshot["audio_module"]["dac0_mode"]
        if dac0_mode == 1:
            self.var_ch.set("Kênh 2-1")
            self.lbl_ch_chip.config(text="✔ Đọc từ chip: Đang dùng Kênh 2-1 (DAC0 Mode = 1)", foreground="#15803D")
        else:
            self.var_ch.set("Kênh 1-2")
            self.lbl_ch_chip.config(text=f"✔ Đọc từ chip: Đang dùng Kênh 1-2 (DAC0 Mode = {dac0_mode})", foreground="#15803D")

        self._set_ui_busy(False)
        self._update_all_tabs()
        self._log(f"ĐÃ ĐỌC XONG CẤU HÌNH CŨ CỦA [{self._get_profile()['short_name']}]! Hãy nhập yêu cầu mới và bấm Bước 1.")

    def _on_sync_chip_error(self, err_msg: str):
        self._set_ui_busy(False, f"Không đọc được cấu hình từ chip: {err_msg}")
        self._log(f"LỖI ĐỌC CHIP: {err_msg}")

    # --- BƯỚC 1 -> BƯỚC 4 ---
    def _start_ai_thread(self):
        if self.is_busy:
            return
        cfg = self._get_cfg()
        physics = compute_acoustic_physics(cfg)
        prof = self._get_profile()
        provider, api_key, model_name = self.var_provider.get(), self.var_apikey.get(), self.var_model.get()
        old_dsp = self.original_chip_dsp

        self._set_ui_busy(True, f"⏳ Đang phân tích & tối ưu cấu hình mới tốt hơn bản cũ cho {prof['short_name']}...")
        threading.Thread(target=self._run_ai_worker, args=(cfg, physics, prof, old_dsp, provider, api_key, model_name), daemon=True).start()

    def _run_ai_worker(self, cfg, physics, prof, old_dsp, provider, api_key, model_name):
        if provider == "Gemini Pro (Trình duyệt)":
            ordered = ["Gemini Pro (Trình duyệt)"]
        else:
            chain = ["Codex (codex.fosta.app)", "Gemini API"]
            ordered = [provider] + [p for p in chain if p != provider]
        prompt = build_ai_prompt(cfg, physics, prof, old_dsp)
        errors = []

        for prov in ordered:
            try:
                if prov == "Gemini Pro (Trình duyệt)":
                    from tkinter import simpledialog
                    self.root.after(0, lambda p=prompt: (self.root.clipboard_clear(), self.root.clipboard_append(p)))
                    import webbrowser
                    webbrowser.open("https://gemini.google.com/app")
                    self.root.after(0, lambda: self._log("[AI] Đã mở Gemini Pro trên trình duyệt mặc định & copy Prompt vào Clipboard."))
                    holder = {"val": None}
                    evt = threading.Event()
                    def _ask():
                        holder["val"] = simpledialog.askstring(
                            "Gemini Pro (Trình duyệt)",
                            "1. Đăng nhập Google trên gemini.google.com.\n"
                            "2. Dán Prompt (Ctrl+V) đã copy sẵn & gửi.\n"
                            "3. Dán JSON kết quả vào đây (Cancel để sang Offline Engine):",
                            parent=self.root,
                        )
                        evt.set()
                    self.root.after(0, _ask)
                    evt.wait()
                    if not holder["val"] or not holder["val"].strip():
                        raise RuntimeError("Người dùng hủy Gemini Pro Trình duyệt.")
                    raw = _extract_json_object(holder["val"])
                else:
                    key = api_key if prov == provider and api_key.strip() else self.DEFAULT_API_KEYS.get(prov, "")
                    mdl = model_name if prov == provider else ("gpt-6.2-sol" if "Codex" in prov else "gemini-2.5-flash")
                    raw = call_ai_api(prov, key, mdl, prompt)
                dsp_result = validate_and_sanitize_dsp(raw, cfg, physics, prof)
                self.root.after(0, lambda res=dsp_result, pv=prov: (
                    self._log(f"[AI] Thành công với nguồn: {pv}"),
                    self._on_ai_success(res),
                ))
                return
            except Exception as e:
                err_msg = str(e)
                errors.append(f"{prov}: {err_msg}")
                self.root.after(0, lambda pv=prov, m=err_msg: self._log(f"[AI Failover] {pv} lỗi ({m}) -> Chuyển nguồn tiếp theo..."))

        try:
            dsp_fallback = generate_offline_dsp(cfg, physics, prof)
            summary_err = " | ".join(errors)
            dsp_fallback["analysis"] = f"[Offline Fallback] " + dsp_fallback.get("analysis", "")
            self.root.after(0, lambda se=summary_err, res=dsp_fallback: (
                self._log(f"[Offline Engine] Tất cả nguồn AI lỗi ({se}) -> Đã dùng Offline Acoustic Engine."),
                self._on_ai_success(res),
            ))
        except Exception as e2:
            err_msg2 = str(e2)
            self.root.after(0, lambda m=err_msg2: self._on_ai_error(m))

    def _on_ai_success(self, dsp_result: dict):
        self.last_ai_dsp = json.loads(json.dumps(dsp_result))
        self.current_dsp = dsp_result
        self.is_ai_proposed = True
        self.is_confirmed = False
        self.has_tested_on_ram = False
        self._set_ui_busy(False)
        self._update_all_tabs()
        ref_meta = dsp_result.get("ref_meta") or load_brand_frequency_reference()
        if ref_meta.get("size_kb"):
            self._log(f"[REF] Đã đọc tong_hop_cac_hang_loa.md ({ref_meta['size_kb']} KB, cập nhật {ref_meta['mtime_str']})")
        elif ref_meta.get("error"):
            self._log(f"[REF] Cảnh báo: {ref_meta['error']}")
        if dsp_result.get("reference_models"):
            self._log(f"[REF] Hãng/model tham chiếu: {', '.join(dsp_result['reference_models'])} | Lý do: {dsp_result.get('reference_reason', '')}")
        if hasattr(self, "_bridge") and self._bridge:
            self._bridge._push_tables_js()
            self._bridge._push_js(f"onBackendState({json.dumps(self._bridge._collect_state())});")
        self._log("AI ĐÃ ĐỀ XUẤT CẤU HÌNH MỚI -> Hãy kiểm tra các bảng rồi bấm 'BƯỚC 2: Xác nhận cấu hình mới'.")

    def _on_ai_error(self, err_msg: str):
        self._set_ui_busy(False, f"Lỗi AI: {err_msg}")
        self._log(f"LỖI AI: {err_msg}")
        messagebox.showerror("Lỗi phân tích AI", err_msg)

    def _confirm_new_config(self):
        if not self.is_ai_proposed or not self.current_dsp:
            return
        prof = self._get_profile()
        self.is_confirmed = True
        self._update_workflow_buttons()
        self._log(f"ĐÃ XÁC NHẬN CẤU HÌNH MỚI CHO {prof['short_name']}! Sẵn sàng cho Bước 3 (Áp dụng thử RAM) hoặc Bước 4A (Lưu .INI).")
        messagebox.showinfo(
            "Đã xác nhận cấu hình",
            f"Cấu hình mới đã được chốt theo chuẩn {prof['exe_name']}.\n"
            "- Bấm 'BƯỚC 3' để áp dụng thử tạm thời trên RAM (chưa lưu Flash).\n"
            "- Hoặc bấm 'BƯỚC 4A' để xuất file .INI."
        )

    def _apply_to_board(self):
        if not self.is_confirmed or not self.board_connected:
            return
        prof = self._get_profile()
        self._set_ui_busy(True, f"⏳ Đang sao lưu bản gốc & nạp thử tạm thời vào RAM ({prof['short_name']})...")
        try:
            self._backup_from_board(prefix=f"pre_test_{prof['short_name']}")
            self.current_dsp["audio_module"]["dac0_mode"] = 1 if self.var_ch.get() == "Kênh 2-1" else 0
            pkts = MVSiliconProtocol.build_profile_packets(self.current_dsp, prof)
            mid_idx = max(1, len(pkts) // 2)
            self._exchange_packets(pkts[:mid_idx], read_size=16)
            time.sleep(0.06)
            if pkts[mid_idx:]:
                self._exchange_packets(pkts[mid_idx:], read_size=16)
            # Read-back verification (0xA7, 0xA8, 0xA4)
            rb_ok = []
            for rc in (0xA7, 0xA8, 0xA4):
                time.sleep(0.04)
                r_raw = self._exchange_packets([MVSiliconProtocol.cmd_query(rc)], read_size=128)
                if r_raw and MVSiliconProtocol.extract_valid_frame(r_raw[0], rc):
                    rb_ok.append(f"0x{rc:02X}")
            self._log(f"[Read-back Verification] Đã xác minh đọc lại từ RAM: {', '.join(rb_ok) if rb_ok else 'Không có phản hồi'}")
            self._read_sys_status()
            self.has_tested_on_ram = True
            self.var_ab_mode.set("B")
            self.lbl_ab_status.config(text="Đang nghe: [B] Bản mới (AI)", foreground="#15803D")
            messagebox.showinfo(
                "Đang chạy thử nghiệm trên RAM",
                "Cấu hình mới đã được nạp TẠM THỜI vào RAM (chưa lưu vào chip).\n"
                "- Hãy nghe thử chất âm.\n"
                "- Nếu ưng ý: bấm 'BƯỚC 4A' (Lưu .INI) hoặc 'BƯỚC 4B' (Lưu cứng vào Flash).\n"
                "- Nếu chưa phù hợp: bấm 'Khôi phục gốc'."
            )
        except Exception as e:
            self._log(f"LỖI NẠP THỬ RAM: {e}")
            messagebox.showerror("Lỗi nạp thử RAM", str(e))
        finally:
            self._set_ui_busy(False)

    def _switch_ab_ram(self, mode: str):
        if self.is_busy or not self.board_connected or not self.has_tested_on_ram:
            return
        prof = self._get_profile()
        self._set_ui_busy(True, f"⏳ Đang chuyển RAM sang chế độ [{mode}]...")
        try:
            if mode == "A":
                frames_hex = self.original_raw_frames
                if not frames_hex and self.last_backup_path and os.path.exists(self.last_backup_path):
                    with open(self.last_backup_path, "r", encoding="utf-8") as f:
                        frames_hex = json.load(f).get("frames_hex", {})
                if not frames_hex:
                    raise RuntimeError("Không có dữ liệu bản gốc để chuyển về [A].")
                pkts = [bytes.fromhex(h) for h in frames_hex.values()]
                self._exchange_packets(pkts, read_size=32)
                self._log(f"[A/B] Đã chuyển RAM sang [A] Bản gốc trên chip ({len(pkts)} gói HEX).")
                self.lbl_ab_status.config(text="Đang nghe: [A] Bản gốc trên chip", foreground="#B45309")
            else:
                self.current_dsp["audio_module"]["dac0_mode"] = 1 if self.var_ch.get() == "Kênh 2-1" else 0
                pkts = MVSiliconProtocol.build_profile_packets(self.current_dsp, prof)
                self._exchange_packets(pkts, read_size=16)
                self._log(f"[A/B] Đã chuyển RAM sang [B] Bản mới (AI) - {prof['short_name']} ({len(pkts)} gói HEX).")
                self.lbl_ab_status.config(text="Đang nghe: [B] Bản mới (AI)", foreground="#15803D")
        except Exception as e:
            err_msg = str(e)
            self._log(f"LỖI CHUYỂN A/B [{mode}]: {err_msg}")
            messagebox.showerror("Lỗi chuyển A/B", err_msg)
        finally:
            self._set_ui_busy(False)

    def _save_flash(self):
        if not self.has_tested_on_ram or not self.board_connected:
            return
        if not messagebox.askyesno("Xác nhận Lưu Flash", "Ghi cứng cấu hình đang nghe thử vào bộ nhớ Flash của mạch (0xFD)?"):
            return
        self._set_ui_busy(True, "⏳ Đang gửi lệnh Lưu Flash (0xFD)...")
        try:
            self._exchange_packets([MVSiliconProtocol.cmd_save_flash()], read_size=16)
            self._log("ĐÃ LƯU CỨNG CẤU HÌNH VÀO FLASH MẠCH (0xFD) THÀNH CÔNG!")
            messagebox.showinfo("Hoàn tất", "Đã lưu cứng cấu hình vào mạch loa (0xFD).")
        except Exception as e:
            messagebox.showerror("Lỗi lưu Flash", str(e))
        finally:
            self._set_ui_busy(False)

    def _switch_ab_ram(self, mode: str):
        if self.is_busy or not self.board_connected or not self.has_tested_on_ram:
            return
        prof = self._get_profile()
        self._set_ui_busy(True, f"⏳ Đang chuyển RAM sang chế độ [{mode}]...")
        try:
            if mode == "A":
                frames_hex = self.original_raw_frames
                if not frames_hex and self.last_backup_path and os.path.exists(self.last_backup_path):
                    with open(self.last_backup_path, "r", encoding="utf-8") as f:
                        frames_hex = json.load(f).get("frames_hex", {})
                if not frames_hex:
                    raise RuntimeError("Không có dữ liệu bản gốc để chuyển về [A].")
                pkts = [bytes.fromhex(h) for h in frames_hex.values()]
                self._exchange_packets(pkts, read_size=32)
                self._log(f"[A/B] Đã chuyển RAM sang [A] Bản gốc trên chip ({len(pkts)} gói HEX).")
                self.lbl_ab_status.config(text="Đang nghe: [A] Bản gốc trên chip", foreground="#B45309")
            else:
                self.current_dsp["audio_module"]["dac0_mode"] = 1 if self.var_ch.get() == "Kênh 2-1" else 0
                pkts = MVSiliconProtocol.build_profile_packets(self.current_dsp, prof)
                self._exchange_packets(pkts, read_size=16)
                self._log(f"[A/B] Đã chuyển RAM sang [B] Bản mới (AI) - {prof['short_name']} ({len(pkts)} gói HEX).")
                self.lbl_ab_status.config(text="Đang nghe: [B] Bản mới (AI)", foreground="#15803D")
        except Exception as e:
            err_msg = str(e)
            self._log(f"LỖI CHUYỂN A/B [{mode}]: {err_msg}")
            messagebox.showerror("Lỗi chuyển A/B", err_msg)
        finally:
            self._set_ui_busy(False)

    def _export_to_ini(self):
        if not self.current_dsp:
            return
        prof = self._get_profile()
        self._export_ini_from_dsp(self.current_dsp, "AI_Tuned", f"Lưu file .INI mới ({prof['short_name']})")

    def _export_original_ini(self):
        if not self.original_chip_dsp:
            return
        prof = self._get_profile()
        self._export_ini_from_dsp(self.original_chip_dsp, "ChipGoc", f"Lưu file .INI gốc từ chip ({prof['short_name']})")

    def _export_ai_ini(self):
        dsp = self.last_ai_dsp or (self.current_dsp if self.is_ai_proposed else None)
        if not dsp:
            return
        prof = self._get_profile()
        self._export_ini_from_dsp(dsp, "AI_Edited", f"Lưu bản .INI AI đã chỉnh sửa ({prof['short_name']})")

    def _export_ini_from_dsp(self, dsp: dict, default_prefix: str, dialog_title: str):
        prof = self._get_profile()
        default_src = os.path.join(APP_DIR, prof["default_ini"])
        src = default_src if os.path.isfile(default_src) else filedialog.askopenfilename(
            title=f"Chọn file .ini gốc làm mẫu cho {prof['short_name']}", filetypes=[("INI files", "*.ini")]
        )
        if not src:
            return

        ts = time.strftime("%Y%m%d_%H%M%S")
        dst = filedialog.asksaveasfilename(
            title=dialog_title,
            initialdir=APP_DIR,
            initialfile=f"{prof['short_name']}_{default_prefix}_{ts}.ini",
            defaultextension=".ini",
            filetypes=[("INI files", "*.ini")],
        )
        if not dst:
            return

        shutil.copy2(src, os.path.join(BACKUP_DIR, f"original_{prof['short_name']}_{ts}_{os.path.basename(src)}"))
        with open(src, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()

        am = dsp["audio_module"]
        am["dac0_mode"] = 1 if self.var_ch.get() == "Kênh 2-1" else 0
        drc, llc, vb, ex, m3p, m3, sw, ns, ph = (
            dsp["drc"], dsp["low_level_comp"], dsp["mvbass"], dsp["exciter"],
            dsp["mv3d_plus"], dsp["mv3d"], dsp["stereo_widener"], dsp["noise_suppressor"], dsp["phase_control"]
        )
        in_q, out_q = db_to_q312(dsp["in_gain_db"]), db_to_q312(dsp["out_gain_db"])

        overrides = {
            "[0x04-ADC0]": {"fade_time": am["adc0_fade_ms"], "dc_blocker": am["adc0_dc_blocker"]},
            "[0x09-DAC0]": {
                "left_volume": db_to_q312(am["dac0_left_db"]), "right_volume": db_to_q312(am["dac0_right_db"]),
                "dither": am["dac0_dither"], "scramble": am["dac0_scramble"], "mode": am["dac0_mode"], "fade_time": am["dac0_fade_ms"],
            },
            "[0x0a-DAC1]": {"left_volume": db_to_q312(am["dac1_vol_db"]), "dither": am["dac0_dither"], "scramble": am["dac0_scramble"], "fade_time": am["dac0_fade_ms"]},
            "[0x81-Noise_Suppressor_Expander]": {"enable": ns["enable"], "threshold": int(round(ns["threshold_db"] * 100)), "ratio": ns["ratio"], "attack": ns["attack_ms"], "release": ns["release_ms"]},
            "[0x97-MV3D]": {"enable": m3["enable"], "intensity": m3["intensity"]},
            "[0x99-MVBass]": {"enable": vb["enable"], "cutoff_frequency": vb["cutoff_hz"], "intensity": vb["intensity"], "enhanced": vb["enhanced"]},
            "[0x9e-Harmonic_Exciter]": {"enable": ex["enable"], "cutoff_frequency": ex["cutoff_hz"], "dry": ex["dry"], "wet": ex["wet"]},
            "[0x9f-Phase_Control]": {"enable": ph["enable"], "phase_difference": ph["invert_180"]},
            "[0xa4-DRC]": {
                "enable": drc["enable"], "mode": drc["mode"], "type": drc["cf_type"],
                "ql": 724, "qh": 724, "fc1": drc["fc1"], "fc2": drc["fc2"],
                **{f"threshold{i+1}": int(round(drc["thresholds_db"][i] * 100)) for i in range(4)},
                **{f"ratio{i+1}": drc["ratios"][i] for i in range(4)},
                **{f"attack{i+1}": drc["attacks_ms"][i] for i in range(4)},
                **{f"release{i+1}": drc["releases_ms"][i] for i in range(4)},
                **{f"pregain{i+1}": db_to_q312(drc["pregains_db"][i]) for i in range(4)},
            },
            "[0xb1-Gain_Control]": {"enable": 1, "mute": 0, "gain": out_q},
        }
        if prof["short_name"] == "NS140ver2":
            overrides.update({
                "[0x92-Low_Level_Compressor]": {"Enable": llc["enable"], "Threshold": int(round(llc["threshold_db"] * 100)), "Gain": int(round(llc["gain_db"] * 100)), "Attack Time": llc["attack_ms"], "Release Time": llc["release_ms"]},
                "[0x98-MV3D_Plus]": {"enable": m3p["enable"], "intensity": m3p["intensity"]},
                "[0x9b-MVBass_Classic]": {"enable": 0},
                "[0x9c-Stereo_Widener]": {"enable": sw["enable"], "shaping": sw["shaping"]},
                "[0xaf-EQ_DRC]": {"enable": 0},
                "[0xbd-Gain_Control]": {"enable": 1, "mute": 0, "gain": in_q},
                "[0xbe-Gain_Control]": {"enable": 1, "mute": 0, "gain": in_q},
                "[0xbf-Gain_Control]": {"enable": 1, "mute": 0, "gain": in_q},
                "[0xc0-Gain_Control]": {"enable": 1, "mute": 0, "gain": in_q},
            })

        eq_sections = {
            "[0xa7-EQ]": (1, dsp["pre_eq_pregain_db"], dsp["use_float_eq"], dsp["pre_eq_bands"]),
            "[0xa8-EQ]": (1, dsp["out_eq_pregain_db"], dsp["use_float_eq"], dsp["out_eq_bands"]),
        }

        section, out_lines = "", []
        for line in lines:
            s = line.strip()
            if s.startswith("[") and s.endswith("]"):
                section = s
                out_lines.append(line)
                continue
            if "=" in s:
                key = s.split("=", 1)[0].strip()
                if section in overrides and key in overrides[section]:
                    out_lines.append(f"{key} = {overrides[section][key]}\n"); continue
                if section in eq_sections:
                    en, pg, calc, bands = eq_sections[section]
                    if key == "enable":
                        out_lines.append(f"enable = {en}\n"); continue
                    if key == "pregain":
                        out_lines.append(f"pregain = {int(round(pg * 256))}\n"); continue
                    if key == "calculation_type" and prof["supports_float_eq"]:
                        out_lines.append(f"calculation_type = {calc}\n"); continue
                    m = re.match(r"filter(\d+)_(enable|type|f0|Q|gain)$", key)
                    if m:
                        b = bands[int(m.group(1)) - 1]
                        val_map = {"enable": b["enable"], "type": b["type"], "f0": b["f0"], "Q": int(round(b["q"] * 1024)), "gain": int(round(b["gain_db"] * 256))}
                        out_lines.append(f"{key} = {val_map[m.group(2)]}\n"); continue
            out_lines.append(line)

        with open(dst, "w", encoding="utf-8") as f:
            f.writelines(out_lines)
        self._log(f"Đã xuất file .INI ({prof['short_name']}): {dst}")
        messagebox.showinfo("Xuất file thành công", f"Đã lưu file .INI cho {prof['short_name']} tại:\n{dst}")

    # --- TIỆN ÍCH ---
    def _log(self, msg: str):
        if not self.log_enabled.get():
            return
        ts = time.strftime("%H:%M:%S")
        prev = str(getattr(self.txt_log, "_textbox", self.txt_log).cget("state"))
        if prev == "disabled":
            self.txt_log.configure(state="normal")
        self.txt_log.insert(tk.END, f"[{ts}] {msg}\n")
        self.txt_log.see(tk.END)
        if prev == "disabled":
            self.txt_log.configure(state="disabled")
        if self.ui_bridge is not None:
            try:
                self.ui_bridge._push_log_js(msg)
            except Exception:
                pass

    def _save_log_file(self):
        dst = filedialog.asksaveasfilename(title="Lưu Log", defaultextension=".txt", filetypes=[("Text", "*.txt")])
        if dst:
            with open(dst, "w", encoding="utf-8") as f:
                f.write(self.txt_log.get("1.0", tk.END))

    def _send_raw_hex_cmd(self):
        try:
            self._exchange_packets([bytes.fromhex(self.var_raw_cmd.get().strip())], read_size=128)
        except Exception as e:
            messagebox.showerror("Lỗi gửi HEX", str(e))

    def _get_cfg(self) -> dict:
        return {
            "height": self.var_h.get(), "width": self.var_w.get(), "depth": self.var_d.get(), "volume": self.var_vol.get(),
            "box_type": self.var_box_type.get(), "box_subtype": self.var_box_sub.get(),
            "treble_driver": self.var_tr_name.get(), "treble_power": self.var_tr_w.get(),
            "mid_driver": self.var_md_name.get(), "mid_power": self.var_md_w.get(),
            "bass_driver": self.var_bs_name.get(), "bass_power": self.var_bs_w.get(),
            "channel_mode": self.var_ch.get(), "sound_goal": self.txt_goal.get("1.0", tk.END).strip(),
        }

    def _calc_volume(self):
        try:
            vol = (float(self.var_h.get()) * float(self.var_w.get()) * float(self.var_d.get())) / 1000.0
            self.var_vol.set(f"{vol:.2f}")
            phys = compute_acoustic_physics(self._get_cfg())
            self._log(f"Thể tích: {vol:.2f}L | Sóng đứng: {phys['modes_hz']}Hz | Baffle: ~{phys['baffle_step_hz']}Hz | HPF: {phys['hpf_rec_hz']}Hz")
        except ValueError:
            messagebox.showerror("Lỗi", "Kích thước phải là số.")

    def _on_box_type_change(self, _evt=None):
        t = self.var_box_type.get()
        opts = ["BB2", "BB3", "BB4"] if t == "Cộng hưởng" else (["Thông hơi in3D", "Thông hơi tròn"] if t == "Thông hơi" else ["Kín hoàn toàn"])
        self.cb_sub["values"] = opts
        self.var_box_sub.set(opts[0])

    def _on_provider_change(self, _evt=None):
        prov = self.var_provider.get()
        self.cb_model["values"] = ["gpt-6.2-sol", "gpt-6.2-astra"] if prov.startswith("Codex") else ["gemini-2.5-flash", "gemini-2.5-pro"]
        self.var_model.set(self.cb_model["values"][0])
        self.var_apikey.set(self.DEFAULT_API_KEYS.get(prov, ""))

    def _fill_eq_tree(self, tree, bands):
        for r in tree.get_children():
            tree.delete(r)
        for b in bands:
            tree.insert("", tk.END, values=(f"f{b['band']-1}", "Bật" if b["enable"] else "Tắt", self.FILTER_NAMES.get(b["type"], str(b["type"])), b["f0"], b["q"], f"{b['gain_db']:+.2f}", b["note"]))

    def _update_all_tabs(self):
        dsp, prof = self.current_dsp, self._get_profile()
        am = dsp["audio_module"]
        for r in self.tree_am.get_children():
            self.tree_am.delete(r)
        for row in [
            ("0x04", "ADC0", "DC Blocker", "Bật" if am["adc0_dc_blocker"] else "Tắt", "Khử điện áp 1 chiều đầu vào"),
            ("0x09", "DAC0", "Output Mode", self.DAC_MODES.get(am["dac0_mode"]), "Đảo kênh L <-> R không cần tháo dây"),
            ("0x09", "DAC0", "Left / Right Vol", f"{am['dac0_left_db']:+.2f} / {am['dac0_right_db']:+.2f} dB", "Cân bằng độ lớn 2 kênh"),
            ("0x09", "DAC0", "Dither / Scramble", f"{'Bật' if am['dac0_dither'] else 'Tắt'} / {self.SCRAMBLE_NAMES.get(am['dac0_scramble'])}", "Giảm méo hài & mượt tiếng"),
            ("0x09", "DAC0", "Fade Time", f"{am['dac0_fade_ms']} ms", "Chống tiếng bụp nguồn"),
        ]:
            self.tree_am.insert("", tk.END, values=row)

        self._fill_eq_tree(self.tree_pre, dsp["pre_eq_bands"])
        self._fill_eq_tree(self.tree_out, dsp["out_eq_bands"])

        for r in self.tree_ext.get_children():
            self.tree_ext.delete(r)
        drc, vb, ex, m3, ns, ph = dsp["drc"], dsp["mvbass"], dsp["exciter"], dsp["mv3d"], dsp["noise_suppressor"], dsp["phase_control"]
        ext_rows = [
            ("0xA7/A8", "Chế độ EQ", "Bật", f"{'Floating-Point' if dsp['use_float_eq'] else 'Fixed-Point'} | Pre={dsp['pre_eq_pregain_db']:+.2f}dB | Out={dsp['out_eq_pregain_db']:+.2f}dB"),
            ("0xA4", "Music DRC", "Bật" if drc["enable"] else "Tắt", f"{self.DRC_MODES.get(drc['mode'])} | {self.DRC_CF.get(drc['cf_type'])} | fc={drc['fc1']}/{drc['fc2']}Hz | TH={drc['thresholds_db']}"),
            ("0x99", "MVBass", "Bật" if vb["enable"] else "Tắt", f"Cutoff={vb['cutoff_hz']}Hz | Intensity={vb['intensity']}%"),
            ("0x9E", "Harmonic Exciter", "Bật" if ex["enable"] else "Tắt", f"Cutoff={ex['cutoff_hz']}Hz | Dry={ex['dry']}% | Wet={ex['wet']}%"),
            ("0x97", "MV3D", "Bật" if m3["enable"] else "Tắt", f"Intensity={m3['intensity']}%"),
            ("0x81", "Noise Suppressor", "Bật" if ns["enable"] else "Tắt", f"TH={ns['threshold_db']}dB | Ratio={ns['ratio']}:1"),
            ("0x9F", "Phase Control", "Bật" if ph["enable"] else "Tắt", "180°" if ph["invert_180"] else "0°"),
            ("0xB1", "Out Gain", "Bật", f"{dsp['out_gain_db']:+.2f} dB"),
        ]
        if prof["short_name"] == "NS140ver2":
            ext_rows.extend([
                ("0x92", "Low Level Comp", "Bật" if dsp["low_level_comp"]["enable"] else "Tắt", f"TH={dsp['low_level_comp']['threshold_db']}dB | +{dsp['low_level_comp']['gain_db']}dB"),
                ("0x98", "MV3D Plus", "Bật" if dsp["mv3d_plus"]["enable"] else "Tắt", f"Intensity={dsp['mv3d_plus']['intensity']}%"),
                ("0x9C", "Stereo Widener", "Bật" if dsp["stereo_widener"]["enable"] else "Tắt", f"Shaping={dsp['stereo_widener']['shaping']}"),
                ("0xBD-C0", "In Gains", "Bật", f"{dsp['in_gain_db']:+.2f} dB (BT/USB/I2S/SPDIF)"),
            ])
        for row in ext_rows:
            self.tree_ext.insert("", tk.END, values=row)

        self.lbl_ai_summary.config(text=f"[{prof['short_name']}] {dsp['analysis']}")
        if self.ui_bridge is not None:
            try:
                self.ui_bridge._push_tables_js()
                self._sync_ui_bridge_state()
            except Exception:
                pass

    def _exchange_packets(self, packets: list[bytes], read_size: int = 256) -> list[bytes]:
        mode, responses = self.var_conn.get(), []
        if mode == "UART (COM)":
            if not serial:
                raise RuntimeError("Chưa cài pyserial.")
            with serial.Serial(self.var_port.get(), 115200, timeout=0.4) as ser:
                for pkt in packets:
                    ser.reset_input_buffer()
                    ser.write(pkt)
                    time.sleep(0.03)
                    resp = ser.read(read_size)
                    responses.append(resp)
                    self.root.after(0, lambda p=pkt, r=resp: self._log(f"[UART TX] {p[:18].hex(' ').upper()} | RX ({len(r)}B)"))
        else:
            if not hid:
                raise RuntimeError("Chưa cài hidapi.")
            dev = hid.device()
            dev.open_path(self.detected_hid_path)
            try:
                for pkt in packets:
                    for i in range(0, len(pkt), 256):
                        dev.write(b"\x00" + pkt[i : i + 256].ljust(256, b"\x00"))
                        if len(pkt) > 256:
                            time.sleep(0.015)
                    time.sleep(0.015)
                    buf = b""
                    if self._hid_use_get_report:
                        try:
                            buf = bytes(dev.get_input_report(0, 257))
                        except Exception:
                            pass
                    else:
                        for _ in range(4):
                            part = bytes(dev.read(257, timeout_ms=30))
                            if not part:
                                break
                            buf += part
                            if b"\x16" in buf:
                                break
                        if not buf:
                            try:
                                buf = bytes(dev.get_input_report(0, 257))
                                if buf:
                                    self._hid_use_get_report = True
                            except Exception:
                                pass
                    responses.append(buf)
                    self.root.after(0, lambda p=pkt, r=buf: self._log(f"[HID TX] {p[:18].hex(' ').upper()} | RX ({len(r)}B)"))
            finally:
                dev.close()
        return responses

    def _read_sys_status(self):
        try:
            resps = self._exchange_packets([MVSiliconProtocol.cmd_query(MVSiliconProtocol.CTRL_SYS_STATUS)], read_size=64)
            st = MVSiliconProtocol.parse_sys_status(MVSiliconProtocol.extract_valid_frame(resps[0], MVSiliconProtocol.CTRL_SYS_STATUS))
            if st:
                info = f"CPU: {st['cpu_mcps']}/{st['cpu_max_mhz']} MCPS | RAM: {st['mem_kb']}/{st['mem_max_kb']} KB"
                self.lbl_status.config(text=f"Bản gốc: {os.path.basename(self.last_backup_path) if self.last_backup_path else 'Chưa'} | {info}", foreground="#15803D")
        except Exception as e:
            self._log(f"LỖI ĐỌC CPU/RAM: {e}")

    def _backup_from_board(self, prefix: str = "auto_backup") -> str:
        ctrls = self._get_profile()["backup_ctrls"]
        raw_resps = self._exchange_packets([MVSiliconProtocol.cmd_query(c) for c in ctrls], read_size=256)
        frames_hex = {}
        for ctrl, raw in zip(ctrls, raw_resps):
            fr = MVSiliconProtocol.extract_valid_frame(raw, ctrl)
            if fr:
                frames_hex[f"0x{ctrl:02X}"] = fr.hex(" ").upper()
        if not frames_hex:
            raise RuntimeError("Không đọc được bản gốc từ mạch! Đã dừng nạp để bảo vệ loa.")
        ts = time.strftime("%Y%m%d_%H%M%S")
        filepath = os.path.join(BACKUP_DIR, f"{prefix}_{ts}.json")
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump({"created_at": time.strftime("%Y-%m-%d %H:%M:%S"), "profile": self.var_profile.get(), "frames_hex": frames_hex}, f, indent=2)
        self.last_backup_path = filepath
        self.original_raw_frames = dict(frames_hex)
        return filepath

    def _manual_backup(self):
        self._set_ui_busy(True, "⏳ Đang sao lưu bản gốc từ mạch...")
        try:
            path = self._backup_from_board(prefix=f"manual_{self._get_profile()['short_name']}")
            messagebox.showinfo("Sao lưu thành công", f"Đã lưu bản gốc tại:\n{path}")
        except Exception as e:
            messagebox.showerror("Lỗi sao lưu", str(e))
        finally:
            self._set_ui_busy(False)

    def _switch_ab_ram(self, mode: str):
        if self.is_busy or not self.board_connected or not self.has_tested_on_ram:
            return
        prof = self._get_profile()
        self._set_ui_busy(True, f"⏳ Đang chuyển RAM sang chế độ [{mode}]...")
        try:
            if mode == "A":
                frames_hex = self.original_raw_frames
                if not frames_hex and self.last_backup_path and os.path.exists(self.last_backup_path):
                    with open(self.last_backup_path, "r", encoding="utf-8") as f:
                        frames_hex = json.load(f).get("frames_hex", {})
                if not frames_hex:
                    raise RuntimeError("Không có dữ liệu bản gốc để chuyển về [A].")
                pkts = [bytes.fromhex(h) for h in frames_hex.values()]
                self._exchange_packets(pkts, read_size=32)
                self._log(f"[A/B] Đã chuyển RAM sang [A] Bản gốc trên chip ({len(pkts)} gói HEX).")
                self.lbl_ab_status.config(text="Đang nghe: [A] Bản gốc trên chip", foreground="#B45309")
            else:
                self.current_dsp["audio_module"]["dac0_mode"] = 1 if self.var_ch.get() == "Kênh 2-1" else 0
                pkts = MVSiliconProtocol.build_profile_packets(self.current_dsp, prof)
                self._exchange_packets(pkts, read_size=16)
                self._log(f"[A/B] Đã chuyển RAM sang [B] Bản mới (AI) - {prof['short_name']} ({len(pkts)} gói HEX).")
                self.lbl_ab_status.config(text="Đang nghe: [B] Bản mới (AI)", foreground="#15803D")
        except Exception as e:
            err_msg = str(e)
            self._log(f"LỖI CHUYỂN A/B [{mode}]: {err_msg}")
            messagebox.showerror("Lỗi chuyển A/B", err_msg)
        finally:
            self._set_ui_busy(False)

    def _restore_backup(self):
        fp = filedialog.askopenfilename(title="Chọn file bản gốc", initialdir=BACKUP_DIR, filetypes=[("Backup JSON", "*.json")])
        if not fp:
            return
        self._set_ui_busy(True, "⏳ Đang khôi phục bản gốc vào RAM...")
        try:
            with open(fp, "r", encoding="utf-8") as f:
                frames_hex = json.load(f).get("frames_hex", {})
            self._exchange_packets([bytes.fromhex(h) for h in frames_hex.values()], read_size=32)
            self.has_tested_on_ram = False
            messagebox.showinfo("Khôi phục thành công", "Đã nạp lại cấu hình gốc vào RAM mạch.")
        except Exception as e:
            messagebox.showerror("Lỗi khôi phục", str(e))
        finally:
            self._set_ui_busy(False)

    def _switch_ab_ram(self, mode: str):
        if self.is_busy or not self.board_connected or not self.has_tested_on_ram:
            return
        prof = self._get_profile()
        self._set_ui_busy(True, f"⏳ Đang chuyển RAM sang chế độ [{mode}]...")
        try:
            if mode == "A":
                frames_hex = self.original_raw_frames
                if not frames_hex and self.last_backup_path and os.path.exists(self.last_backup_path):
                    with open(self.last_backup_path, "r", encoding="utf-8") as f:
                        frames_hex = json.load(f).get("frames_hex", {})
                if not frames_hex:
                    raise RuntimeError("Không có dữ liệu bản gốc để chuyển về [A].")
                pkts = [bytes.fromhex(h) for h in frames_hex.values()]
                self._exchange_packets(pkts, read_size=32)
                self._log(f"[A/B] Đã chuyển RAM sang [A] Bản gốc trên chip ({len(pkts)} gói HEX).")
                self.lbl_ab_status.config(text="Đang nghe: [A] Bản gốc trên chip", foreground="#B45309")
            else:
                self.current_dsp["audio_module"]["dac0_mode"] = 1 if self.var_ch.get() == "Kênh 2-1" else 0
                pkts = MVSiliconProtocol.build_profile_packets(self.current_dsp, prof)
                self._exchange_packets(pkts, read_size=16)
                self._log(f"[A/B] Đã chuyển RAM sang [B] Bản mới (AI) - {prof['short_name']} ({len(pkts)} gói HEX).")
                self.lbl_ab_status.config(text="Đang nghe: [B] Bản mới (AI)", foreground="#15803D")
        except Exception as e:
            err_msg = str(e)
            self._log(f"LỖI CHUYỂN A/B [{mode}]: {err_msg}")
            messagebox.showerror("Lỗi chuyển A/B", err_msg)
        finally:
            self._set_ui_busy(False)


HTML_UI = r"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>ANX MVSilicon AI DSP Studio</title>
<script src="https://cdn.tailwindcss.com"></script>
<style>
  body { font-family: 'Segoe UI', system-ui, sans-serif; background: #F4F2FF; color: #1E1B4B; overflow: hidden; }
  ::-webkit-scrollbar { width: 6px; height: 6px; }
  ::-webkit-scrollbar-track { background: transparent; }
  ::-webkit-scrollbar-thumb { background: #D4CCFF; border-radius: 999px; }
  ::-webkit-scrollbar-thumb:hover { background: #6D4AFF; }
</style>
</head>
<body class="h-screen w-screen flex select-none">

  <!-- 1. FAR-LEFT PURPLE GRADIENT RAIL (76px) -->
  <aside class="w-[76px] shrink-0 bg-gradient-to-b from-[#6D4AFF] to-[#5532F7] text-white flex flex-col items-center py-4 justify-between shadow-lg">
    <div class="w-11 h-11 rounded-2xl bg-white text-[#6D4AFF] font-extrabold text-xl flex items-center justify-center shadow">N</div>
    <nav class="flex flex-col gap-2 w-full px-2">
      <button onclick="switchMainTab('effect', 0)" id="rail-home" class="rail-btn bg-white/20 rounded-xl py-2.5 flex flex-col items-center gap-1 text-[10px] font-semibold hover:bg-white/25 transition">
        <span class="text-base">🏠</span><span>Trang chủ</span>
      </button>
      <button onclick="switchMainTab('module')" id="rail-mod" class="rail-btn rounded-xl py-2.5 flex flex-col items-center gap-1 text-[10px] font-semibold hover:bg-white/20 transition">
        <span class="text-base">🎛️</span><span>Module</span>
      </button>
      <button onclick="switchMainTab('effect', 0)" id="rail-eq" class="rail-btn rounded-xl py-2.5 flex flex-col items-center gap-1 text-[10px] font-semibold hover:bg-white/20 transition">
        <span class="text-base">📈</span><span>Pre/Out</span>
      </button>
      <button onclick="switchMainTab('effect', 2)" id="rail-drc" class="rail-btn rounded-xl py-2.5 flex flex-col items-center gap-1 text-[10px] font-semibold hover:bg-white/20 transition">
        <span class="text-base">⚡</span><span>DRC</span>
      </button>
      <button onclick="switchMainTab('log')" id="rail-log" class="rail-btn rounded-xl py-2.5 flex flex-col items-center gap-1 text-[10px] font-semibold hover:bg-white/20 transition">
        <span class="text-base">📄</span><span>Log HEX</span>
      </button>
    </nav>
    <div class="w-10 h-10 rounded-full bg-white/20 border border-white/40 flex items-center justify-center text-sm font-bold">AI</div>
  </aside>

  <!-- MAIN SHELL -->
  <div class="flex-1 flex flex-col min-w-0">

    <!-- 2. TOP HEADER BAR (64px) -->
    <header class="h-16 shrink-0 bg-white border-b border-[#EAE6FF] px-6 flex items-center justify-between">
      <div class="flex items-center gap-3">
        <div class="w-10 h-10 rounded-xl bg-[#EFEAFF] text-[#6D4AFF] flex items-center justify-center text-lg font-bold">🎚️</div>
        <div>
          <h1 class="text-base font-bold text-[#1E1B4B] leading-tight">Cấu hình Lọc & Mạch</h1>
          <p class="text-xs text-[#6B7280]">Chỉnh sửa, lọc và xử lý âm thanh chuyên nghiệp (MVSilicon DSP)</p>
        </div>
      </div>
      <div class="flex items-center gap-3">
        <span id="hdr-badge" class="px-3.5 py-1.5 rounded-full text-xs font-semibold bg-[#FEF3C7] text-[#B45309] border border-[#FDE68A]">
          Chưa kết nối loa | Chế độ mô phỏng / xuất .INI
        </span>
      </div>
    </header>

    <!-- CONTENT AREA -->
    <div class="flex-1 flex gap-4 p-4 min-h-0">

      <!-- LEFT SIDEBAR (370px) -->
      <aside class="w-[370px] shrink-0 overflow-y-auto pr-1 pb-6 flex flex-col gap-2.5">

        <!-- Card Mạch & Preset -->
        <div class="bg-white rounded-2xl border border-[#E4DFFF] shadow-sm p-4">
          <div class="flex items-center justify-between mb-2">
            <span class="text-xs font-bold uppercase tracking-wider text-[#6D4AFF]">Mạch & Firmware</span>
            <button onclick="apiCall('bind_current_fw')" class="text-[11px] font-semibold px-2.5 py-1 rounded-lg bg-[#EFEAFF] text-[#6D4AFF] hover:bg-[#E2D9FF]">Ghi nhớ FW</button>
          </div>
          <select id="sel-profile" onchange="onProfileChange()" class="w-full rounded-xl border border-[#E4DFFF] bg-[#FAF8FF] px-3 py-2 text-xs font-semibold text-[#1E1B4B] focus:outline-none focus:border-[#6D4AFF]"></select>
          <p id="lbl-profile-info" class="text-[11px] text-[#6B7280] mt-2 leading-relaxed"></p>
        </div>

        <!-- Card Thông số Lọc & Mạch -->
        <div class="bg-white rounded-2xl border border-[#E4DFFF] shadow-sm p-3.5 flex flex-col gap-2">
          <span class="text-xs font-bold uppercase tracking-wider text-[#6D4AFF]">Thông số Thùng & Loa 3-Way</span>

          <!-- Cụm Chọn Chế độ Hoạt động (gọn 3 hàng) -->
          <div class="flex flex-col gap-1.5 bg-[#FAF8FF] border border-[#E4DFFF] rounded-xl p-2">
            <div class="grid grid-cols-3 gap-1">
              <button type="button" id="sys-10" onclick="setSystemMode('1.0')" class="sys-btn py-1 rounded-lg text-[10px] font-bold bg-white text-[#6B7280] border border-[#E4DFFF]">1.0 Mono</button>
              <button type="button" id="sys-11" onclick="setSystemMode('1.1')" class="sys-btn py-1 rounded-lg text-[10px] font-bold bg-[#6D4AFF] text-white">1.1 Sub+Mid/Hi</button>
              <button type="button" id="sys-20" onclick="setSystemMode('2.0')" class="sys-btn py-1 rounded-lg text-[10px] font-bold bg-white text-[#6B7280] border border-[#E4DFFF]">2.0 Stereo</button>
            </div>
            <div class="flex items-center gap-1.5">
              <span class="text-[10px] font-semibold text-[#6B7280] whitespace-nowrap">Gu chất âm:</span>
              <select id="sel-house-sound" onchange="onHouseSoundChange()" class="flex-1 rounded-lg border border-[#E4DFFF] bg-white px-2 py-1 text-[11px] font-semibold text-[#1E1B4B]">
                <option value="Harman Reference" selected>Harman Reference</option>
                <option value="Bang & Olufsen (B&O)">Bang &amp; Olufsen (B&amp;O)</option>
                <option value="JBL Pro">JBL Pro</option>
                <option value="Marshall">Marshall</option>
                <option value="Bose">Bose</option>
                <option value="Bowers & Wilkins (B&W)">Bowers &amp; Wilkins (B&amp;W)</option>
                <option value="Devialet">Devialet</option>
              </select>
            </div>
          </div>

          <div class="grid grid-cols-2 gap-2">
            <div><label class="text-[11px] text-[#6B7280]">Cao (cm)</label><input id="inp-h" value="20" class="w-full rounded-xl border border-[#E4DFFF] bg-[#FAF8FF] px-2.5 py-1.5 text-xs font-semibold" /></div>
            <div><label class="text-[11px] text-[#6B7280]">Ngang (cm)</label><input id="inp-w" value="35" class="w-full rounded-xl border border-[#E4DFFF] bg-[#FAF8FF] px-2.5 py-1.5 text-xs font-semibold" /></div>
            <div><label class="text-[11px] text-[#6B7280]">Sâu (cm)</label><input id="inp-d" value="18" class="w-full rounded-xl border border-[#E4DFFF] bg-[#FAF8FF] px-2.5 py-1.5 text-xs font-semibold" /></div>
            <div><label class="text-[11px] text-[#6B7280]">Thể tích (L)</label><input id="inp-vol" value="12.60" class="w-full rounded-xl border border-[#E4DFFF] bg-[#FAF8FF] px-2.5 py-1.5 text-xs font-semibold" /></div>
          </div>
          <button onclick="calcVolume()" class="w-full py-2 rounded-xl bg-[#EFEAFF] text-[#6D4AFF] text-xs font-bold hover:bg-[#E2D9FF] transition">Tính thể tích & Âm học thùng</button>

          <div class="grid grid-cols-2 gap-2">
            <select id="sel-box-type" class="rounded-xl border border-[#E4DFFF] bg-[#FAF8FF] px-2.5 py-1.5 text-xs font-semibold">
              <option>Thông hơi</option><option>Cộng hưởng</option><option>Thùng kín</option>
            </select>
            <select id="sel-box-sub" class="rounded-xl border border-[#E4DFFF] bg-[#FAF8FF] px-2.5 py-1.5 text-xs font-semibold">
              <option>Thông hơi in3D</option><option>Thông hơi tròn</option>
            </select>
          </div>

          <div class="flex flex-col gap-1.5 text-xs">
            <div class="flex gap-1 items-center"><span class="w-11 text-[#6B7280]">Treble</span><input id="inp-tr" value="Treble Dome 4 Ohm" class="flex-1 rounded-lg border border-[#E4DFFF] bg-[#FAF8FF] px-2 py-1" /><input id="inp-tr-rng" value="2500-20000" title="Dải tần (Hz)" class="w-20 rounded-lg border border-[#E4DFFF] bg-[#FAF8FF] px-1 py-1 text-center text-[10px]" /><input id="inp-tr-w" value="40" class="w-10 rounded-lg border border-[#E4DFFF] bg-[#FAF8FF] px-1 py-1 text-center" /></div>
            <div class="flex gap-1 items-center"><span class="w-11 text-[#6B7280]">Mid</span><input id="inp-md" value="Pioneer 6 Ohm" class="flex-1 rounded-lg border border-[#E4DFFF] bg-[#FAF8FF] px-2 py-1" /><input id="inp-md-rng" value="180-3500" title="Dải tần (Hz)" class="w-20 rounded-lg border border-[#E4DFFF] bg-[#FAF8FF] px-1 py-1 text-center text-[10px]" /><input id="inp-md-w" value="75" class="w-10 rounded-lg border border-[#E4DFFF] bg-[#FAF8FF] px-1 py-1 text-center" /></div>
            <div class="flex gap-1 items-center"><span class="w-11 text-[#6B7280]">Bass</span><input id="inp-bs" value="Bombox 4" class="flex-1 rounded-lg border border-[#E4DFFF] bg-[#FAF8FF] px-2 py-1" /><input id="inp-bs-rng" value="45-250" title="Dải tần (Hz)" class="w-20 rounded-lg border border-[#E4DFFF] bg-[#FAF8FF] px-1 py-1 text-center text-[10px]" /><input id="inp-bs-w" value="65" class="w-10 rounded-lg border border-[#E4DFFF] bg-[#FAF8FF] px-1 py-1 text-center" /></div>
          </div>

          <div id="dac-ch-box" class="text-xs flex flex-col gap-1 pt-1 border-t border-[#F0ECFF]">
            <label class="flex items-center gap-2 cursor-pointer"><input type="radio" name="dac-ch" value="Kênh 1-2" checked class="accent-[#6D4AFF]" /><span>Kênh 1-2 (Trái = Sub | Phải = Mid+Treble)</span></label>
            <label class="flex items-center gap-2 cursor-pointer"><input type="radio" name="dac-ch" value="Kênh 2-1" class="accent-[#6D4AFF]" /><span>Kênh 2-1 (Đảo ngược DAC0: L &lt;-&gt; R)</span></label>
            <span id="lbl-ch-chip" class="text-[11px] text-[#6B7280]">Chip DAC0: Chưa đọc (Cắm loa để tự đồng bộ)</span>
          </div>

          <div class="pt-1 border-t border-[#F0ECFF]">
            <label class="text-[11px] font-semibold text-[#6B7280]">Mong muốn chất âm & AI</label>
            <textarea id="txt-goal" rows="3" class="w-full mt-1 rounded-xl border border-[#E4DFFF] bg-[#FAF8FF] p-2 text-xs">Với củ [Treble] thì tiếng sáng hơn; Với củ [Mid] ngọt hơn thiên về lời nhiều hơn; Với củ loa "Bass" tiếng đánh lực hơn trầm chắc hơn. Kiểm soát tránh vỡ tiếng.</textarea>
            <div class="grid grid-cols-2 gap-2 mt-2">
              <select id="sel-prov" class="rounded-xl border border-[#E4DFFF] bg-[#FAF8FF] px-2 py-1.5 text-xs">
                <option>Codex (codex.fosta.app)</option><option>Gemini API</option><option>Gemini Web (Pro)</option><option>Gemini Pro (Trình duyệt)</option>
              </select>
              <input id="inp-model" value="gpt-6.2-sol" class="rounded-xl border border-[#E4DFFF] bg-[#FAF8FF] px-2 py-1.5 text-xs" />
            </div>
            <input id="inp-key" type="password" placeholder="API Key" class="w-full mt-2 rounded-xl border border-[#E4DFFF] bg-[#FAF8FF] px-2.5 py-1.5 text-xs" />
            <div class="flex items-center justify-between gap-2 mt-1.5">
              <button type="button" onclick="apiCall('login_gemini_web')" class="px-2.5 py-1 rounded-lg bg-[#EFEAFF] text-[#6D4AFF] text-[11px] font-bold hover:bg-[#E2D9FF]">🌐 Đăng nhập Gemini Web</button>
              <span id="lbl-gemini-web" class="text-[10px] text-[#6B7280] font-semibold">Chưa đăng nhập</span>
            </div>
            <button id="btn-step-by-step" onclick="runStepByStep()" class="w-full mt-2.5 py-2 rounded-xl bg-[#6D4AFF] text-white text-xs font-bold hover:bg-[#5B38F5] shadow-sm disabled:opacity-40 transition">⚡ Thực hiện yêu cầu (Từng bước)</button>
            <div id="lbl-step-progress" class="text-[11px] text-[#6D4AFF] font-semibold mt-1.5 hidden"></div>
          </div>
        </div>
      </aside>

      <!-- CENTER & RIGHT WORKSPACE -->
      <main class="flex-1 flex flex-col gap-3 min-w-0">

        <!-- Banner trạng thái mạch -->
        <div id="banner-detect" class="rounded-xl bg-[#FFF6E5] border border-[#FDE68A] px-4 py-2.5 flex items-center justify-between">
          <span id="lbl-detect" class="text-xs font-bold text-[#B45309]">🔴 Đang dò tìm loa MVSilicon... (Cắm cáp USB/UART & đóng ACPWorkbench.exe)</span>
          <button onclick="alert('1. Cắm loa -> Tự nhận diện FW & đọc chip\n2. Bấm Bước 1 (Phân tích) -> Bước 2 (Xác nhận) -> Bước 3 (Thử RAM)\n3. Dùng [A]/[B] để nghe so sánh trực tiếp trên RAM\n4. Bấm Bước 4A (Lưu .INI) hoặc 4B (Lưu Flash)')" class="px-3 py-1 rounded-lg bg-white text-[#6D4AFF] text-xs font-bold border border-[#E4DFFF] hover:bg-[#EFEAFF]">Hướng dẫn</button>
        </div>

        <!-- 2 Columns: Data Tables (left) + Tools & A/B (right) -->
        <div class="flex-1 flex gap-3 min-h-0">

          <!-- Left Data Card -->
          <div class="flex-1 bg-white rounded-2xl border border-[#E4DFFF] shadow-sm p-3 flex flex-col min-w-0 overflow-hidden">
            <div class="mb-2 rounded-xl bg-[#FAF8FF] border border-[#E4DFFF] p-2 shrink-0 overflow-hidden">
              <div class="flex items-center justify-between gap-2 mb-1">
                <span class="text-[11px] font-bold text-[#6D4AFF] whitespace-nowrap">🌊 Wave Sound UI (20Hz – 20kHz)</span>
                <div class="flex gap-1.5 shrink-0">
                  <button id="btn-pink-noise" onclick="togglePinkNoise()" class="px-2 py-1 rounded-lg bg-[#FEF3C7] text-[#B45309] text-[11px] font-bold hover:bg-[#FDE68A] whitespace-nowrap">🔊 Pink Noise</button>
                  <button id="btn-mic-rta" onclick="toggleMicRta()" class="px-2 py-1 rounded-lg bg-[#EFEAFF] text-[#6D4AFF] text-[11px] font-bold hover:bg-[#E2D9FF] whitespace-nowrap">🎙️ Đo Mic</button>
                  <button id="btn-load-av" onclick="loadAudioVideoRta()" class="px-2 py-1 rounded-lg bg-[#E0F2FE] text-[#0369A1] text-[11px] font-bold hover:bg-[#BAE6FD] whitespace-nowrap">🎵 Nạp Audio/Video</button>
                  <button onclick="captureRtaAndAnalyze()" class="px-2 py-1 rounded-lg bg-[#6D4AFF] text-white text-[11px] font-bold hover:bg-[#5B38F5] whitespace-nowrap">📌 Chốt &amp; Phân tích</button>
                </div>
              </div>
              <canvas id="wave-canvas" height="110" class="w-full block rounded-lg bg-white border border-[#EAE6FF]"></canvas>
            </div>
            <!-- 3-BAND QUICK SLIDERS (NHÁP AN TOÀN) -->
            <div class="mb-2 rounded-xl bg-[#FAF8FF] border border-[#E4DFFF] px-2.5 py-1.5 flex flex-wrap items-center justify-between gap-2 shrink-0 text-[11px]">
              <div class="flex items-center gap-2">
                <span class="font-bold text-[#6D4AFF]">Bass</span>
                <input id="sl-bass" type="range" min="-6" max="6" step="0.5" value="2.5" oninput="onQuickBandSlide('bass',this.value,false)" onchange="onQuickBandSlide('bass',this.value,true)" class="w-20 accent-[#6D4AFF]" />
                <span id="val-bass" class="w-10 font-mono font-bold text-[#1E1B4B]">+2.5</span>
              </div>
              <div class="flex items-center gap-2">
                <span class="font-bold text-[#059669]">Mid</span>
                <input id="sl-mid" type="range" min="-6" max="6" step="0.5" value="1.5" oninput="onQuickBandSlide('mid',this.value,false)" onchange="onQuickBandSlide('mid',this.value,true)" class="w-20 accent-[#059669]" />
                <span id="val-mid" class="w-10 font-mono font-bold text-[#1E1B4B]">+1.5</span>
              </div>
              <div class="flex items-center gap-2">
                <span class="font-bold text-[#B45309]">Treble</span>
                <input id="sl-treble" type="range" min="-6" max="6" step="0.5" value="0" oninput="onQuickBandSlide('treble',this.value,false)" onchange="onQuickBandSlide('treble',this.value,true)" class="w-20 accent-[#F59E0B]" />
                <span id="val-treble" class="w-10 font-mono font-bold text-[#1E1B4B]">+0.0</span>
              </div>
              <div class="flex items-center gap-1.5">
                <span id="lbl-rt-ram" class="text-[10px] font-semibold text-[#6B7280] mr-1">Chưa kết nối</span>
                <button onclick="applyRAM()" class="px-2.5 py-1 rounded-lg bg-[#6D4AFF] text-white font-bold hover:bg-[#5B38F5]">Áp thử RAM</button>
                <button onclick="switchAB('A')" class="px-2.5 py-1 rounded-lg bg-[#EFEAFF] text-[#6D4AFF] font-bold hover:bg-[#E2D9FF]">Hoàn tác [A]</button>
              </div>
            </div>
            <div class="flex items-center gap-2 border-b border-[#F0ECFF] pb-2 mb-2 shrink-0">
              <button onclick="switchMainTab('module')" id="tab-btn-module" class="px-3.5 py-1.5 rounded-xl text-xs font-bold text-[#6B7280] hover:bg-[#F4F2FF]">Audio Module</button>
              <button onclick="switchMainTab('effect', 0)" id="tab-btn-effect" class="px-3.5 py-1.5 rounded-xl text-xs font-bold bg-[#6D4AFF] text-white">Audio Effect</button>
              <button onclick="switchMainTab('log')" id="tab-btn-log" class="px-3.5 py-1.5 rounded-xl text-xs font-bold text-[#6B7280] hover:bg-[#F4F2FF]">Log</button>
            </div>

            <!-- Tab Module -->
            <div id="panel-module" class="hidden flex-1 flex flex-col min-h-0 overflow-auto">
              <div class="flex flex-wrap gap-2 mb-2 shrink-0">
                <button onclick="apiCall('inspect_chip_deep')" class="px-3 py-1 rounded-lg bg-[#EFEAFF] text-[#6D4AFF] text-xs font-bold hover:bg-[#E2D9FF]">🔍 Quét sâu Chip (Read-only)</button>
                <button onclick="apiCall('knob_register_diff')" class="px-3 py-1 rounded-lg bg-[#FAF8FF] border border-[#E4DFFF] text-[#1E1B4B] text-xs font-bold hover:border-[#6D4AFF]">🎛️ Chụp trước / So sánh xoay núm</button>
                <button onclick="apiCall('analyze_all_modules')" class="px-3 py-1 rounded-lg bg-[#6D4AFF] text-white text-xs font-bold hover:bg-[#5B38F5]">📋 Analyze All Modules</button>
              </div>
              <table class="w-full text-xs text-left">
                <thead class="bg-[#FAF8FF] text-[#6B7280] uppercase text-[10px]">
                  <tr><th class="p-2">Mã</th><th class="p-2">Mô-đun</th><th class="p-2">Thông số</th><th class="p-2">Giá trị</th><th class="p-2">Tác dụng</th></tr>
                </thead>
                <tbody id="tbody-am" class="divide-y divide-[#F4F2FF]"></tbody>
              </table>
            </div>

            <!-- Tab Effect -->
            <div id="panel-effect" class="flex-1 flex flex-col min-h-0">
              <div class="flex gap-2 mb-2">
                <button onclick="switchSubTab(0)" id="sub-btn-0" class="px-3 py-1 rounded-lg text-xs font-bold bg-[#EFEAFF] text-[#6D4AFF]">Pre-EQ 0xA7</button>
                <button onclick="switchSubTab(1)" id="sub-btn-1" class="px-3 py-1 rounded-lg text-xs font-bold text-[#6B7280] hover:bg-[#F4F2FF]">Out-EQ 0xA8</button>
                <button onclick="switchSubTab(2)" id="sub-btn-2" class="px-3 py-1 rounded-lg text-xs font-bold text-[#6B7280] hover:bg-[#F4F2FF]">DRC & Các khối hiệu ứng</button>
              </div>
              <div id="sub-panel-0" class="flex-1 overflow-auto">
                <div class="flex gap-1.5 mb-1.5 text-[11px]">
                  <button onclick="filterDriverBand('all')" id="drv-all" class="px-2.5 py-0.5 rounded-lg bg-[#6D4AFF] text-white font-bold">Tất cả</button>
                  <button onclick="filterDriverBand('bass')" id="drv-bass" class="px-2.5 py-0.5 rounded-lg bg-[#EFEAFF] text-[#6D4AFF] font-bold">Bass (&lt;250Hz)</button>
                  <button onclick="filterDriverBand('mid')" id="drv-mid" class="px-2.5 py-0.5 rounded-lg bg-[#EFEAFF] text-[#6D4AFF] font-bold">Mid (250–2.5kHz)</button>
                  <button onclick="filterDriverBand('treble')" id="drv-treble" class="px-2.5 py-0.5 rounded-lg bg-[#EFEAFF] text-[#6D4AFF] font-bold">Treble (&gt;2.5kHz)</button>
                </div>
                <div class="mb-2 rounded-xl bg-[#FAF8FF] border border-[#E4DFFF] p-2">
                  <div class="text-xs font-bold text-[#6D4AFF] mb-1.5">0x99 MVBass • 0x9E Harmonic Exciter • 0x81 Noise Suppressor</div>
                  <div class="flex flex-col gap-1.5 text-[11px]">
                    <div class="flex flex-wrap items-center gap-2">
                      <label class="font-semibold w-28"><input type="checkbox" onchange="apiCall('update_effect_block','mvbass','en',this.checked?1:0)" class="accent-[#6D4AFF] mr-1"/>MVBass (0x99)</label>
                      <span class="text-[#6B7280]">Cutoff:</span><input type="number" value="85" min="40" max="300" onchange="apiCall('update_effect_block','mvbass','cutoff',this.value)" class="w-14 rounded border border-[#E4DFFF] bg-white px-1"/>
                      <span class="text-[#6B7280]">Int (%):</span><input type="number" value="15" min="0" max="100" onchange="apiCall('update_effect_block','mvbass','intensity',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/>
                    </div>
                    <div class="flex flex-wrap items-center gap-2">
                      <label class="font-semibold w-28"><input type="checkbox" onchange="apiCall('update_effect_block','exciter','en',this.checked?1:0)" class="accent-[#6D4AFF] mr-1"/>Exciter (0x9E)</label>
                      <span class="text-[#6B7280]">Cutoff:</span><input type="number" value="3500" min="1000" max="10000" onchange="apiCall('update_effect_block','exciter','cutoff',this.value)" class="w-16 rounded border border-[#E4DFFF] bg-white px-1"/>
                      <span class="text-[#6B7280]">Dry%:</span><input type="number" value="85" min="0" max="100" onchange="apiCall('update_effect_block','exciter','dry',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/>
                      <span class="text-[#6B7280]">Wet%:</span><input type="number" value="12" min="0" max="100" onchange="apiCall('update_effect_block','exciter','wet',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/>
                    </div>
                    <div class="flex flex-wrap items-center gap-2">
                      <label class="font-semibold w-28"><input type="checkbox" checked onchange="apiCall('update_effect_block','ns','en',this.checked?1:0)" class="accent-[#6D4AFF] mr-1"/>Noise Gate (0x81)</label>
                      <span class="text-[#6B7280]">Thresh (dB):</span><input type="number" value="-72" min="-90" max="-30" onchange="apiCall('update_effect_block','ns','thresh',this.value)" class="w-14 rounded border border-[#E4DFFF] bg-white px-1"/>
                      <span class="text-[#6B7280]">Ratio:</span><input type="number" step="0.5" value="3.0" min="1" max="10" onchange="apiCall('update_effect_block','ns','ratio',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/>
                    </div>
                  </div>
                </div>
                <table class="w-full text-xs text-left">
                  <thead class="bg-[#FAF8FF] text-[#6B7280] uppercase text-[10px]">
                    <tr><th class="p-2">Band</th><th class="p-2">Bật</th><th class="p-2">Loại lọc</th><th class="p-2">f0 (Hz)</th><th class="p-2">Q</th><th class="p-2">Gain (dB)</th><th class="p-2">Ghi chú</th></tr>
                  </thead>
                  <tbody id="tbody-pre" class="divide-y divide-[#F4F2FF]"></tbody>
                </table>
              </div>
              <div id="sub-panel-1" class="hidden flex-1 overflow-auto">
                <div class="mb-2 rounded-xl bg-[#FAF8FF] border border-[#E4DFFF] p-2">
                  <div class="text-xs font-bold text-[#6D4AFF] mb-1.5">0x99 MVBass • 0x9E Harmonic Exciter • 0x81 Noise Suppressor</div>
                  <div class="flex flex-col gap-1.5 text-[11px]">
                    <div class="flex flex-wrap items-center gap-2">
                      <label class="font-semibold w-28"><input type="checkbox" onchange="apiCall('update_effect_block','mvbass','en',this.checked?1:0)" class="accent-[#6D4AFF] mr-1"/>MVBass (0x99)</label>
                      <span class="text-[#6B7280]">Cutoff:</span><input type="number" value="85" min="40" max="300" onchange="apiCall('update_effect_block','mvbass','cutoff',this.value)" class="w-14 rounded border border-[#E4DFFF] bg-white px-1"/>
                      <span class="text-[#6B7280]">Int (%):</span><input type="number" value="15" min="0" max="100" onchange="apiCall('update_effect_block','mvbass','intensity',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/>
                    </div>
                    <div class="flex flex-wrap items-center gap-2">
                      <label class="font-semibold w-28"><input type="checkbox" onchange="apiCall('update_effect_block','exciter','en',this.checked?1:0)" class="accent-[#6D4AFF] mr-1"/>Exciter (0x9E)</label>
                      <span class="text-[#6B7280]">Cutoff:</span><input type="number" value="3500" min="1000" max="10000" onchange="apiCall('update_effect_block','exciter','cutoff',this.value)" class="w-16 rounded border border-[#E4DFFF] bg-white px-1"/>
                      <span class="text-[#6B7280]">Dry%:</span><input type="number" value="85" min="0" max="100" onchange="apiCall('update_effect_block','exciter','dry',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/>
                      <span class="text-[#6B7280]">Wet%:</span><input type="number" value="12" min="0" max="100" onchange="apiCall('update_effect_block','exciter','wet',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/>
                    </div>
                    <div class="flex flex-wrap items-center gap-2">
                      <label class="font-semibold w-28"><input type="checkbox" checked onchange="apiCall('update_effect_block','ns','en',this.checked?1:0)" class="accent-[#6D4AFF] mr-1"/>Noise Gate (0x81)</label>
                      <span class="text-[#6B7280]">Thresh (dB):</span><input type="number" value="-72" min="-90" max="-30" onchange="apiCall('update_effect_block','ns','thresh',this.value)" class="w-14 rounded border border-[#E4DFFF] bg-white px-1"/>
                      <span class="text-[#6B7280]">Ratio:</span><input type="number" step="0.5" value="3.0" min="1" max="10" onchange="apiCall('update_effect_block','ns','ratio',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/>
                    </div>
                  </div>
                </div>
                <table class="w-full text-xs text-left">
                  <thead class="bg-[#FAF8FF] text-[#6B7280] uppercase text-[10px]">
                    <tr><th class="p-2">Band</th><th class="p-2">Bật</th><th class="p-2">Loại lọc</th><th class="p-2">f0 (Hz)</th><th class="p-2">Q</th><th class="p-2">Gain (dB)</th><th class="p-2">Ghi chú</th></tr>
                  </thead>
                  <tbody id="tbody-out" class="divide-y divide-[#F4F2FF]"></tbody>
                </table>
              </div>
              <div id="sub-panel-2" class="hidden flex-1 overflow-auto">
                <div class="mb-2 rounded-xl bg-[#FAF8FF] border border-[#E4DFFF] p-2">
                  <div class="flex flex-wrap items-center justify-between gap-2 mb-1.5 text-xs">
                    <span class="font-bold text-[#6D4AFF]">0xA4 Music DRC (3-Band + Full Limiter)</span>
                    <div class="flex items-center gap-2">
                      <span class="text-[11px] text-[#6B7280]">fc1 (Hz):</span>
                      <input id="drc-fc1" type="number" value="180" onchange="apiCall('update_drc_cf','fc1',this.value)" class="w-16 rounded border border-[#E4DFFF] bg-white px-1.5 py-0.5 text-xs" />
                      <span class="text-[11px] text-[#6B7280]">fc2 (Hz):</span>
                      <input id="drc-fc2" type="number" value="2500" onchange="apiCall('update_drc_cf','fc2',this.value)" class="w-16 rounded border border-[#E4DFFF] bg-white px-1.5 py-0.5 text-xs" />
                    </div>
                  </div>
                  <table class="w-full text-[11px] text-left">
                    <thead class="text-[#6B7280] uppercase text-[10px]">
                      <tr><th class="p-1">Dải</th><th class="p-1">Bật</th><th class="p-1">Thresh (dB)</th><th class="p-1">Ratio</th><th class="p-1">Attack (ms)</th><th class="p-1">Release (ms)</th></tr>
                    </thead>
                    <tbody id="tbody-drc-0xa4" class="divide-y divide-[#EAE6FF]">
                      <tr><td class="p-1 font-semibold">Low Band</td><td class="p-1"><input type="checkbox" checked onchange="apiCall('update_drc_band',0,'en',this.checked?1:0)" class="accent-[#6D4AFF]"/></td><td class="p-1"><input type="number" step="0.5" value="-6.0" onchange="apiCall('update_drc_band',0,'thresh',this.value)" class="w-14 rounded border border-[#E4DFFF] bg-white px-1"/></td><td class="p-1"><input type="number" step="0.5" value="3.0" onchange="apiCall('update_drc_band',0,'ratio',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/></td><td class="p-1"><input type="number" step="0.5" value="10" onchange="apiCall('update_drc_band',0,'att',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/></td><td class="p-1"><input type="number" step="5" value="120" onchange="apiCall('update_drc_band',0,'rel',this.value)" class="w-14 rounded border border-[#E4DFFF] bg-white px-1"/></td></tr>
                      <tr><td class="p-1 font-semibold">Mid Band</td><td class="p-1"><input type="checkbox" checked onchange="apiCall('update_drc_band',1,'en',this.checked?1:0)" class="accent-[#6D4AFF]"/></td><td class="p-1"><input type="number" step="0.5" value="-3.0" onchange="apiCall('update_drc_band',1,'thresh',this.value)" class="w-14 rounded border border-[#E4DFFF] bg-white px-1"/></td><td class="p-1"><input type="number" step="0.5" value="2.0" onchange="apiCall('update_drc_band',1,'ratio',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/></td><td class="p-1"><input type="number" step="0.5" value="15" onchange="apiCall('update_drc_band',1,'att',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/></td><td class="p-1"><input type="number" step="5" value="150" onchange="apiCall('update_drc_band',1,'rel',this.value)" class="w-14 rounded border border-[#E4DFFF] bg-white px-1"/></td></tr>
                      <tr><td class="p-1 font-semibold">High Band</td><td class="p-1"><input type="checkbox" checked onchange="apiCall('update_drc_band',2,'en',this.checked?1:0)" class="accent-[#6D4AFF]"/></td><td class="p-1"><input type="number" step="0.5" value="-4.0" onchange="apiCall('update_drc_band',2,'thresh',this.value)" class="w-14 rounded border border-[#E4DFFF] bg-white px-1"/></td><td class="p-1"><input type="number" step="0.5" value="2.5" onchange="apiCall('update_drc_band',2,'ratio',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/></td><td class="p-1"><input type="number" step="0.5" value="8" onchange="apiCall('update_drc_band',2,'att',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/></td><td class="p-1"><input type="number" step="5" value="100" onchange="apiCall('update_drc_band',2,'rel',this.value)" class="w-14 rounded border border-[#E4DFFF] bg-white px-1"/></td></tr>
                      <tr><td class="p-1 font-semibold">Full Limiter</td><td class="p-1"><input type="checkbox" checked onchange="apiCall('update_drc_band',3,'en',this.checked?1:0)" class="accent-[#6D4AFF]"/></td><td class="p-1"><input type="number" step="0.5" value="-1.5" onchange="apiCall('update_drc_band',3,'thresh',this.value)" class="w-14 rounded border border-[#E4DFFF] bg-white px-1"/></td><td class="p-1"><input type="number" step="0.5" value="10.0" onchange="apiCall('update_drc_band',3,'ratio',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/></td><td class="p-1"><input type="number" step="0.5" value="2" onchange="apiCall('update_drc_band',3,'att',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/></td><td class="p-1"><input type="number" step="5" value="80" onchange="apiCall('update_drc_band',3,'rel',this.value)" class="w-14 rounded border border-[#E4DFFF] bg-white px-1"/></td></tr>
                    </tbody>
                  </table>
                </div>
                <div class="mb-2 rounded-xl bg-[#FAF8FF] border border-[#E4DFFF] p-2">
                  <div class="text-xs font-bold text-[#6D4AFF] mb-1.5">0x99 MVBass • 0x9E Harmonic Exciter • 0x81 Noise Suppressor</div>
                  <div class="flex flex-col gap-1.5 text-[11px]">
                    <div class="flex flex-wrap items-center gap-2">
                      <label class="font-semibold w-28"><input type="checkbox" onchange="apiCall('update_effect_block','mvbass','en',this.checked?1:0)" class="accent-[#6D4AFF] mr-1"/>MVBass (0x99)</label>
                      <span class="text-[#6B7280]">Cutoff:</span><input type="number" value="85" min="40" max="300" onchange="apiCall('update_effect_block','mvbass','cutoff',this.value)" class="w-14 rounded border border-[#E4DFFF] bg-white px-1"/>
                      <span class="text-[#6B7280]">Int (%):</span><input type="number" value="15" min="0" max="100" onchange="apiCall('update_effect_block','mvbass','intensity',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/>
                    </div>
                    <div class="flex flex-wrap items-center gap-2">
                      <label class="font-semibold w-28"><input type="checkbox" onchange="apiCall('update_effect_block','exciter','en',this.checked?1:0)" class="accent-[#6D4AFF] mr-1"/>Exciter (0x9E)</label>
                      <span class="text-[#6B7280]">Cutoff:</span><input type="number" value="3500" min="1000" max="10000" onchange="apiCall('update_effect_block','exciter','cutoff',this.value)" class="w-16 rounded border border-[#E4DFFF] bg-white px-1"/>
                      <span class="text-[#6B7280]">Dry%:</span><input type="number" value="85" min="0" max="100" onchange="apiCall('update_effect_block','exciter','dry',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/>
                      <span class="text-[#6B7280]">Wet%:</span><input type="number" value="12" min="0" max="100" onchange="apiCall('update_effect_block','exciter','wet',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/>
                    </div>
                    <div class="flex flex-wrap items-center gap-2">
                      <label class="font-semibold w-28"><input type="checkbox" checked onchange="apiCall('update_effect_block','ns','en',this.checked?1:0)" class="accent-[#6D4AFF] mr-1"/>Noise Gate (0x81)</label>
                      <span class="text-[#6B7280]">Thresh (dB):</span><input type="number" value="-72" min="-90" max="-30" onchange="apiCall('update_effect_block','ns','thresh',this.value)" class="w-14 rounded border border-[#E4DFFF] bg-white px-1"/>
                      <span class="text-[#6B7280]">Ratio:</span><input type="number" step="0.5" value="3.0" min="1" max="10" onchange="apiCall('update_effect_block','ns','ratio',this.value)" class="w-12 rounded border border-[#E4DFFF] bg-white px-1"/>
                    </div>
                  </div>
                </div>
                <table class="w-full text-xs text-left">
                  <thead class="bg-[#FAF8FF] text-[#6B7280] uppercase text-[10px]">
                    <tr><th class="p-2">Mã</th><th class="p-2">Khối hiệu ứng</th><th class="p-2">Trạng thái</th><th class="p-2">Thông số chi tiết</th></tr>
                  </thead>
                  <tbody id="tbody-ext" class="divide-y divide-[#F4F2FF]"></tbody>
                </table>
              </div>
            </div>

            <!-- Tab Log -->
            <div id="panel-log" class="hidden flex-1 flex flex-col min-h-0 gap-2">
              <div class="flex gap-2">
                <button onclick="document.getElementById('txt-log').value=''" class="px-3 py-1 rounded-lg bg-[#FAF8FF] border border-[#E4DFFF] text-xs font-semibold">Xóa Log</button>
                <button onclick="apiCall('save_log_file', document.getElementById('txt-log').value)" class="px-3 py-1 rounded-lg bg-[#FAF8FF] border border-[#E4DFFF] text-xs font-semibold">Lưu Log (.txt)</button>
              </div>
              <textarea id="txt-log" readonly class="flex-1 rounded-xl border border-[#E4DFFF] bg-[#FAF8FF] p-3 font-mono text-[11px] text-[#1E1B4B]"></textarea>
              <div class="flex gap-2">
                <input id="inp-raw-hex" value="A5 5A 00 00 16" class="flex-1 rounded-xl border border-[#E4DFFF] bg-[#FAF8FF] px-3 py-1.5 font-mono text-xs" />
                <button onclick="apiCall('send_raw_hex_cmd', document.getElementById('inp-raw-hex').value)" class="px-4 py-1.5 rounded-xl bg-[#6D4AFF] text-white text-xs font-bold hover:bg-[#5B38F5]">Gửi HEX</button>
              </div>
            </div>
          </div>

          <!-- Right Column: CÔNG CỤ & THIẾT BỊ -->
          <div class="w-[270px] shrink-0 bg-white rounded-2xl border border-[#E4DFFF] shadow-sm p-4 flex flex-col gap-3">
            <span class="text-xs font-bold uppercase tracking-wider text-[#6D4AFF]">Công cụ & Thiết bị</span>

            <div class="rounded-xl bg-[#FAF8FF] border border-[#E4DFFF] p-3 flex flex-col gap-2">
              <span class="text-[11px] font-bold text-[#6B7280]">So sánh A/B tức thì (RAM)</span>
              <button id="btn-ab-a" onclick="switchAB('A')" disabled class="w-full py-2.5 rounded-xl border border-[#E4DFFF] bg-white text-xs font-bold text-[#1E1B4B] disabled:opacity-40 hover:border-[#6D4AFF] transition">[A] Bản gốc chip</button>
              <button id="btn-ab-b" onclick="switchAB('B')" disabled class="w-full py-2.5 rounded-xl border border-[#E4DFFF] bg-white text-xs font-bold text-[#1E1B4B] disabled:opacity-40 hover:border-[#6D4AFF] transition">[B] Bản mới (AI)</button>
              <span id="lbl-ab-status" class="text-[11px] font-semibold text-[#6B7280]">Chưa nạp thử RAM</span>
            </div>

            <div class="grid grid-cols-2 gap-2">
              <select id="sel-conn" class="rounded-xl border border-[#E4DFFF] bg-[#FAF8FF] px-2 py-1.5 text-xs font-semibold"><option>USB HID</option><option>UART (COM)</option></select>
              <input id="inp-port" placeholder="COM..." class="rounded-xl border border-[#E4DFFF] bg-[#FAF8FF] px-2 py-1.5 text-xs" />
            </div>

            <div class="grid grid-cols-2 gap-2 text-xs font-semibold">
              <button id="btn-detect" onclick="apiCall('trigger_detect_once', document.getElementById('sel-conn').value, document.getElementById('inp-port').value)" class="py-2 rounded-xl bg-[#EFEAFF] text-[#6D4AFF] hover:bg-[#E2D9FF]">Dò lại</button>
              <button id="btn-sync-chip" onclick="apiCall('sync_from_chip')" disabled class="py-2 rounded-xl bg-[#FAF8FF] border border-[#E4DFFF] hover:border-[#6D4AFF] disabled:opacity-40">Đọc từ chip</button>
              <button id="btn-cpu" onclick="apiCall('read_sys_status')" disabled class="py-2 rounded-xl bg-[#FAF8FF] border border-[#E4DFFF] hover:border-[#6D4AFF] disabled:opacity-40">CPU/RAM</button>
              <button id="btn-backup" onclick="apiCall('manual_backup')" disabled class="py-2 rounded-xl bg-[#FAF8FF] border border-[#E4DFFF] hover:border-[#6D4AFF] disabled:opacity-40">Sao lưu</button>
              <button id="btn-restore" onclick="apiCall('restore_backup')" disabled class="py-2 rounded-xl bg-[#FAF8FF] border border-[#E4DFFF] hover:border-[#6D4AFF] disabled:opacity-40">Khôi phục gốc</button>
              <button id="btn-export-orig" onclick="apiCall('export_original_ini')" disabled class="py-2 rounded-xl bg-[#FAF8FF] border border-[#E4DFFF] hover:border-[#6D4AFF] disabled:opacity-40">Xuất .INI gốc</button>
              <button id="btn-export-ai" onclick="apiCall('export_ai_ini')" disabled class="col-span-2 py-2 rounded-xl bg-[#EFEAFF] border border-[#D4CCFF] text-[#5532F7] hover:bg-[#E2D9FF] disabled:opacity-40">Lưu .INI bản AI đã chỉnh</button>
            </div>
          </div>
        </div>

        <!-- Bottom Workflow Bar -->
        <div class="bg-white rounded-2xl border border-[#E4DFFF] shadow-sm px-4 py-3 flex flex-col gap-2">
          <div id="lbl-ai-summary" class="text-xs text-[#4B5563] font-medium">Cắm loa -> Tool tự nhận diện mạch (T1plus / NS140ver2) theo FW & đọc cấu hình cũ.</div>
          <div class="flex flex-wrap gap-2">
            <button id="btn-step1" onclick="startAI()" class="px-4 py-2 rounded-xl bg-[#6D4AFF] text-white text-xs font-bold hover:bg-[#5B38F5] shadow-sm">Bước 1: Phân tích</button>
            <button id="btn-step2" onclick="apiCall('confirm_new_config')" disabled class="px-4 py-2 rounded-xl bg-[#EFEAFF] border border-[#D4CCFF] text-[#5532F7] text-xs font-bold disabled:opacity-40 hover:bg-[#E2D9FF]">Bước 2: Xác nhận</button>
            <button id="btn-step3" onclick="applyRAM()" disabled class="px-4 py-2 rounded-xl bg-[#EFEAFF] border border-[#D4CCFF] text-[#5532F7] text-xs font-bold disabled:opacity-40 hover:bg-[#E2D9FF]">Bước 3: Thử RAM</button>
            <button id="btn-step4a" onclick="apiCall('export_to_ini')" disabled class="px-4 py-2 rounded-xl bg-[#EFEAFF] border border-[#D4CCFF] text-[#5532F7] text-xs font-bold disabled:opacity-40 hover:bg-[#E2D9FF]">Bước 4A: Lưu .INI</button>
            <button id="btn-step4b" onclick="apiCall('save_flash')" disabled class="px-4 py-2 rounded-xl bg-[#EFEAFF] border border-[#D4CCFF] text-[#5532F7] text-xs font-bold disabled:opacity-40 hover:bg-[#E2D9FF]">Bước 4B: Lưu Flash</button>
          </div>
        </div>

      </main>
    </div>
  </div>

<script>
  function switchMainTab(tab, subIdx) {
    ['module', 'effect', 'log'].forEach(t => {
      document.getElementById('panel-' + t).classList.toggle('hidden', t !== tab);
      const btn = document.getElementById('tab-btn-' + t);
      if (t === tab) { btn.className = 'px-3.5 py-1.5 rounded-xl text-xs font-bold bg-[#6D4AFF] text-white'; }
      else { btn.className = 'px-3.5 py-1.5 rounded-xl text-xs font-bold text-[#6B7280] hover:bg-[#F4F2FF]'; }
    });
    if (tab === 'effect' && typeof subIdx === 'number') switchSubTab(subIdx);
  }
  function switchSubTab(idx) {
    [0, 1, 2].forEach(i => {
      document.getElementById('sub-panel-' + i).classList.toggle('hidden', i !== idx);
      const btn = document.getElementById('sub-btn-' + i);
      if (i === idx) { btn.className = 'px-3 py-1 rounded-lg text-xs font-bold bg-[#EFEAFF] text-[#6D4AFF]'; }
      else { btn.className = 'px-3 py-1 rounded-lg text-xs font-bold text-[#6B7280] hover:bg-[#F4F2FF]'; }
    });
  }
  async function apiCall(method, ...args) {
    if (!window.pywebview || !window.pywebview.api) return;
    return await window.pywebview.api[method](...args);
  }
  function onProfileChange() {
    apiCall('on_profile_change', document.getElementById('sel-profile').value);
  }
  function calcVolume() {
    apiCall('calc_volume', document.getElementById('inp-h').value, document.getElementById('inp-w').value, document.getElementById('inp-d').value);
  }
  function runStepByStep() {
    const ch = document.querySelector('input[name="dac-ch"]:checked').value;
    apiCall('run_step_by_step', {
      h: document.getElementById('inp-h').value, w: document.getElementById('inp-w').value,
      d: document.getElementById('inp-d').value, vol: document.getElementById('inp-vol').value,
      box_type: document.getElementById('sel-box-type').value, box_sub: document.getElementById('sel-box-sub').value,
      tr_name: document.getElementById('inp-tr').value + ' (' + document.getElementById('inp-tr-rng').value + 'Hz)', tr_w: document.getElementById('inp-tr-w').value,
      md_name: document.getElementById('inp-md').value + ' (' + document.getElementById('inp-md-rng').value + 'Hz)', md_w: document.getElementById('inp-md-w').value,
      bs_name: document.getElementById('inp-bs').value + ' (' + document.getElementById('inp-bs-rng').value + 'Hz)', bs_w: document.getElementById('inp-bs-w').value,
      ch: ch, goal: document.getElementById('txt-goal').value,
      provider: document.getElementById('sel-prov').value, model: document.getElementById('inp-model').value,
      apikey: document.getElementById('inp-key').value
    });
  }
  let currentSystemMode = '1.1';
  function onHouseSoundChange() {
    drawWaveSound();
    apiCall('on_house_sound_change', document.getElementById('sel-house-sound').value);
  }
  function setSystemMode(mode) {
    currentSystemMode = mode;
    [['sys-10', '1.0'], ['sys-11', '1.1'], ['sys-20', '2.0']].forEach(([id, m]) => {
      const b = document.getElementById(id);
      if (b) b.className = m === mode ? 'sys-btn py-1 rounded-lg text-[10px] font-bold bg-[#6D4AFF] text-white' : 'sys-btn py-1 rounded-lg text-[10px] font-bold bg-white text-[#6B7280] border border-[#E4DFFF]';
    });
    const box = document.getElementById('dac-ch-box');
    if (box) box.classList.toggle('hidden', mode !== '1.1');
    drawWaveSound();
  }
  let rtaStream = null, rtaCtx = null, rtaAnalyser = null, rtaRaf = null, lastRtaBins = null, peakBins = null, wavePhase = 0;
  function startWaveLoop() {
    if (rtaRaf) return;
    const loop = () => {
      wavePhase += 0.12;
      if (rtaAnalyser) {
        const buf = new Uint8Array(rtaAnalyser.frequencyBinCount);
        rtaAnalyser.getByteFrequencyData(buf);
        const raw = Array.from(buf.slice(0, 64)).map(v => ((v / 255) * 30) - 18);
        if (!lastRtaBins) lastRtaBins = raw.slice();
        if (!peakBins) peakBins = raw.slice();
        for (let i = 0; i < raw.length; i++) {
          lastRtaBins[i] = Math.max(raw[i], lastRtaBins[i] * 0.85 + (-18) * 0.15);
          peakBins[i] = Math.max(lastRtaBins[i], peakBins[i] - 0.18);
        }
      }
      drawWaveSound();
      rtaRaf = requestAnimationFrame(loop);
    };
    rtaRaf = requestAnimationFrame(loop);
  }
  function drawWaveSound() {
    const cv = document.getElementById('wave-canvas');
    if (!cv) return;
    const w = cv.width = cv.clientWidth || 520;
    const h = cv.height = 110;
    const ctx = cv.getContext('2d');
    ctx.clearRect(0, 0, w, h);
    const fx = (hz) => ((Math.log10(hz) - Math.log10(20)) / (Math.log10(20000) - Math.log10(20))) * w;
    const dbY = (db) => h - ((db + 18) / 30) * h;
    const x1 = fx(180), x2 = fx(2500);
    ctx.fillStyle = 'rgba(109, 74, 255, 0.06)'; ctx.fillRect(0, 0, x1, h);
    ctx.fillStyle = 'rgba(16, 185, 129, 0.05)'; ctx.fillRect(x1, 0, x2 - x1, h);
    ctx.fillStyle = 'rgba(245, 158, 11, 0.06)'; ctx.fillRect(x2, 0, w - x2, h);
    ctx.font = 'bold 10px Segoe UI';
    ctx.fillStyle = '#6D4AFF'; ctx.fillText('BASS', 8, 13);
    ctx.fillStyle = '#059669'; ctx.fillText('MID', x1 + 8, 13);
    ctx.fillStyle = '#B45309'; ctx.fillText('TREBLE', x2 + 8, 13);
    ctx.setLineDash([4, 4]); ctx.strokeStyle = '#C4B5FD'; ctx.lineWidth = 1;
    [[55, 'HPF 55Hz'], [180, 'X-Over 180Hz'], [2500, '2.5kHz']].forEach(([hz, lbl]) => {
      const x = fx(hz); ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
      ctx.fillStyle = '#6B7280'; ctx.font = '9px Segoe UI'; ctx.fillText(lbl, x + 3, 24);
    });
    ctx.setLineDash([]);
    // Axis labels
    ctx.fillStyle = '#9CA3AF'; ctx.font = '9px Segoe UI';
    [20, 100, 500, 1000, 5000, 20000].forEach(hz => {
      const lbl = hz >= 1000 ? (hz / 1000) + 'kHz' : hz + 'Hz';
      ctx.fillText(lbl, Math.min(w - 28, Math.max(2, fx(hz) - 10)), h - 4);
    });
    [[12, '+12dB'], [0, '0dB'], [-12, '-12dB']].forEach(([db, lbl]) => {
      ctx.fillText(lbl, 4, Math.max(10, Math.min(h - 12, dbY(db) + 3)));
    });
    // Legend top-right
    ctx.fillStyle = '#6D4AFF'; ctx.fillRect(w - 155, 6, 10, 3);
    ctx.fillStyle = '#4B5563'; ctx.fillText('Mục tiêu', w - 142, 11);
    ctx.fillStyle = '#10B981'; ctx.fillRect(w - 82, 6, 10, 3);
    ctx.fillStyle = '#4B5563'; ctx.fillText('Mic RTA', w - 69, 11);
    // Target EQ curve + Live Harmonic Wave + Gradient
    const grad = ctx.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, 'rgba(109, 74, 255, 0.28)');
    grad.addColorStop(1, 'rgba(109, 74, 255, 0.02)');
    ctx.beginPath();
    for (let i = 0; i <= 100; i++) {
      const hz = 20 * Math.pow(1000, i / 100);
      let db = 0;
      if (hz < 50) db = -12 * ((50 - hz) / 30);
      else if (hz < 100) db = 2.5;
      else if (hz > 140 && hz < 240) db = -2.0;
      else if (hz > 4500 && hz < 6000) db = -1.5;
      const amp = pinkNode ? 1.6 : (hz < 100 ? 1.1 : 0.7);
      const waveDb = db + Math.sin(wavePhase + i * 0.22) * amp;
      const x = (i / 100) * w, y = dbY(waveDb);
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    }
    ctx.strokeStyle = '#6D4AFF'; ctx.lineWidth = 2.2; ctx.stroke();
    ctx.lineTo(w, h); ctx.lineTo(0, h); ctx.closePath(); ctx.fillStyle = grad; ctx.fill();
    if (lastRtaBins) {
      ctx.strokeStyle = '#10B981'; ctx.lineWidth = 1.6; ctx.beginPath();
      for (let i = 0; i < lastRtaBins.length; i++) {
        const x = (i / (lastRtaBins.length - 1)) * w, y = dbY(lastRtaBins[i]);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.stroke();
      if (peakBins) {
        ctx.strokeStyle = 'rgba(16, 185, 129, 0.45)'; ctx.lineWidth = 1; ctx.beginPath();
        for (let i = 0; i < peakBins.length; i++) {
          const x = (i / (peakBins.length - 1)) * w, y = dbY(peakBins[i]);
          if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
        }
        ctx.stroke();
      }
    }
  }

  async function loadAudioVideoRta() {
    appendLog('[Audio/Video RTA] Đang mở hộp thoại chọn file ghi âm / video...');
    const res = await apiCall('load_audio_video_file');
    if (res && res.ok && Array.isArray(res.pts)) {
      micRtaPts = res.pts;
      drawWaveSound();
      appendLog(`[Audio/Video RTA] Đã phân tích phổ từ: ${res.filename} -> Tự động chạy phân tích AI...`);
      await runStep1();
    } else if (res && res.err) {
      appendLog(`[Audio/Video RTA Error] ${res.err}`);
    }
  }
  let simRtaActive = false;
  async function toggleMicRta() {
    const btn = document.getElementById('btn-mic-rta');
    if (rtaAnalyser || simRtaActive) {
      if (rtaStream) rtaStream.getTracks().forEach(t => t.stop());
      rtaStream = null; rtaAnalyser = null; simRtaActive = false;
      btn.textContent = '🎙️ Đo Mic';
      appendLog('[Mic RTA] Đã dừng đo Mic.');
      return;
    }
    appendLog('[Mic RTA] Đang khởi tạo micro...');
    try {
      rtaStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      rtaCtx = new (window.AudioContext || window.webkitAudioContext)();
      const src = rtaCtx.createMediaStreamSource(rtaStream);
      rtaAnalyser = rtaCtx.createAnalyser(); rtaAnalyser.fftSize = 256; rtaAnalyser.smoothingTimeConstant = 0.8;
      src.connect(rtaAnalyser);
      btn.textContent = '⏹ Dừng Mic';
      appendLog('[Mic RTA] Đang thu sóng trực tiếp từ Microphone.');
    } catch (err) {
      simRtaActive = true;
      btn.textContent = '⏹ Dừng Mic';
      appendLog('[Mic RTA] Không mở được Mic phần cứng (' + err.message + ') -> Chạy Mic RTA mô phỏng.');
      const simTick = () => {
        if (!simRtaActive) return;
        const raw = Array.from({ length: 64 }, (_, i) => -4 + Math.sin(wavePhase * 1.3 + i * 0.25) * 4 + (Math.random() - 0.5) * 2.5);
        if (!lastRtaBins) lastRtaBins = raw.slice();
        if (!peakBins) peakBins = raw.slice();
        for (let i = 0; i < raw.length; i++) {
          lastRtaBins[i] = Math.max(raw[i], lastRtaBins[i] * 0.85 + (-18) * 0.15);
          peakBins[i] = Math.max(lastRtaBins[i], peakBins[i] - 0.18);
        }
        setTimeout(simTick, 50);
      };
      simTick();
    }
  }

  async function loadAudioVideoRta() {
    appendLog('[Audio/Video RTA] Đang mở hộp thoại chọn file ghi âm / video...');
    const res = await apiCall('load_audio_video_file');
    if (res && res.ok && Array.isArray(res.pts)) {
      micRtaPts = res.pts;
      drawWaveSound();
      appendLog(`[Audio/Video RTA] Đã phân tích phổ từ: ${res.filename} -> Tự động chạy phân tích AI...`);
      await runStep1();
    } else if (res && res.err) {
      appendLog(`[Audio/Video RTA Error] ${res.err}`);
    }
  }
  let pinkCtx = null, pinkNode = null;
  function togglePinkNoise() {
    const btn = document.getElementById('btn-pink-noise');
    if (pinkNode) {
      try { pinkNode.disconnect(); pinkCtx.close(); } catch (_) {}
      pinkNode = null; pinkCtx = null; btn.textContent = '🔊 Pink Noise'; return;
    }
    try {
      pinkCtx = new (window.AudioContext || window.webkitAudioContext)();
      const bufSize = 4096;
      pinkNode = pinkCtx.createScriptProcessor(bufSize, 1, 1);
      let b0 = 0, b1 = 0, b2 = 0, b3 = 0, b4 = 0, b5 = 0, b6 = 0;
      pinkNode.onaudioprocess = (e) => {
        const out = e.outputBuffer.getChannelData(0);
        for (let i = 0; i < bufSize; i++) {
          const white = Math.random() * 2 - 1;
          b0 = 0.99886 * b0 + white * 0.0555179;
          b1 = 0.99332 * b1 + white * 0.0750759;
          b2 = 0.96900 * b2 + white * 0.1538520;
          b3 = 0.86650 * b3 + white * 0.3104856;
          b4 = 0.55000 * b4 + white * 0.5329522;
          b5 = -0.7616 * b5 - white * 0.0168980;
          out[i] = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362) * 0.04;
          b6 = white * 0.115926;
        }
      };
      pinkNode.connect(pinkCtx.destination);
      btn.textContent = '⏹ Dừng Noise';
    } catch (err) {
      appendLog('[Pink Noise] Không phát được (' + err.message + ')');
    }
  }

  async function loadAudioVideoRta() {
    appendLog('[Audio/Video RTA] Đang mở hộp thoại chọn file ghi âm / video...');
    const res = await apiCall('load_audio_video_file');
    if (res && res.ok && Array.isArray(res.pts)) {
      micRtaPts = res.pts;
      drawWaveSound();
      appendLog(`[Audio/Video RTA] Đã phân tích phổ từ: ${res.filename} -> Tự động chạy phân tích AI...`);
      await runStep1();
    } else if (res && res.err) {
      appendLog(`[Audio/Video RTA Error] ${res.err}`);
    }
  }
  function captureRtaAndAnalyze() {
    let rtaNote = '';
    if (lastRtaBins && lastRtaBins.length) {
      const dips = [], peaks = [];
      for (let i = 0; i < lastRtaBins.length; i++) {
        const hz = Math.round(20 * Math.pow(1000, i / (lastRtaBins.length - 1)));
        const db = lastRtaBins[i];
        const band = hz < 180 ? 'Bass' : (hz < 2500 ? 'Mid' : 'Treble');
        if (db < -3.0 && dips.length < 3) dips.push(`${band} ${hz}Hz (${db.toFixed(1)}dB)`);
        if (db > 3.0 && peaks.length < 3) peaks.push(`${band} ${hz}Hz (+${db.toFixed(1)}dB)`);
      }
      rtaNote = ` Kết quả đo Mic: Thiếu [${dips.join(', ') || 'Không'}] | Dư [${peaks.join(', ') || 'Không'}].`;
      appendLog('[Mic RTA]' + rtaNote);
      const sum = document.getElementById('lbl-ai-summary');
      if (sum) sum.textContent = rtaNote;
    } else {
      appendLog('[Mic RTA] Chưa có dữ liệu Mic -> Phân tích theo Target Curve & thông số thùng.');
    }
    startAI(rtaNote);
  }
  function startAI(extraNote = '') {
    const ch = document.querySelector('input[name="dac-ch"]:checked').value;
    apiCall('start_ai_analysis', {
      h: document.getElementById('inp-h').value, w: document.getElementById('inp-w').value,
      d: document.getElementById('inp-d').value, vol: document.getElementById('inp-vol').value,
      box_type: document.getElementById('sel-box-type').value, box_sub: document.getElementById('sel-box-sub').value,
      tr_name: document.getElementById('inp-tr').value + ' (' + document.getElementById('inp-tr-rng').value + 'Hz)', tr_w: document.getElementById('inp-tr-w').value,
      md_name: document.getElementById('inp-md').value + ' (' + document.getElementById('inp-md-rng').value + 'Hz)', md_w: document.getElementById('inp-md-w').value,
      bs_name: document.getElementById('inp-bs').value + ' (' + document.getElementById('inp-bs-rng').value + 'Hz)', bs_w: document.getElementById('inp-bs-w').value,
      ch: ch, goal: document.getElementById('txt-goal').value,
      provider: document.getElementById('sel-prov').value, model: document.getElementById('inp-model').value,
      apikey: document.getElementById('inp-key').value
    });
  }
  function applyRAM() {
    const ch = document.querySelector('input[name="dac-ch"]:checked').value;
    apiCall('apply_to_board', ch);
  }
  function switchAB(mode) {
    const ch = document.querySelector('input[name="dac-ch"]:checked').value;
    apiCall('switch_ab_ram', mode, ch);
  }
  let rtTimer = null;
  function onQuickBandSlide(band, val, immediate) {
    const num = Number(val);
    const lbl = document.getElementById('val-' + band);
    if (lbl) lbl.textContent = (num >= 0 ? '+' : '') + num.toFixed(1);
    const idx = band === 'bass' ? 1 : (band === 'mid' ? 2 : 3);
    drawWaveSound();
    if (rtTimer) clearTimeout(rtTimer);
    rtTimer = setTimeout(() => {
      apiCall('realtime_band_ram', idx, String(num));
    }, immediate ? 0 : 150);
  }
  let currentDriverFilter = 'all';
  function filterDriverBand(drv) {
    currentDriverFilter = drv;
    ['all', 'bass', 'mid', 'treble'].forEach(d => {
      const b = document.getElementById('drv-' + d);
      if (b) b.className = d === drv ? 'px-2.5 py-0.5 rounded-lg bg-[#6D4AFF] text-white font-bold' : 'px-2.5 py-0.5 rounded-lg bg-[#EFEAFF] text-[#6D4AFF] font-bold';
    });
    document.querySelectorAll('#tbody-pre tr').forEach(tr => {
      const inp = tr.querySelector('input[type="number"]');
      const f0 = inp ? Number(inp.value) : 1000;
      const show = drv === 'all' || (drv === 'bass' && f0 < 250) || (drv === 'mid' && f0 >= 250 && f0 <= 2500) || (drv === 'treble' && f0 > 2500);
      tr.style.display = show ? '' : 'none';
    });
  }
  function appendLog(line) {
    const el = document.getElementById('txt-log');
    if (el) { el.value += line + '\n'; el.scrollTop = el.scrollHeight; }
  }
  function renderDspTables(data) {
    if (!data) return;
    const fOpts = [[0,'Peaking'],[1,'LowShelf'],[2,'HighShelf'],[3,'LowPass'],[4,'HighPass'],[5,'BandPass'],[6,'Notch']];
    const mkEq = (tbl, rows) => (rows || []).map((b, idx) => {
      const cls = b.en ? 'text-[#1E1B4B]' : 'text-[#9CA3AF]';
      const gCls = b.en ? 'font-bold text-[#059669]' : 'text-[#9CA3AF]';
      const sel = fOpts.map(([v, n]) => `<option value="${v}" ${Number(b.type)===v?'selected':''}>${n}</option>`).join('');
      return `<tr class="${cls}"><td class="p-1.5">${b.band}</td><td class="p-1.5"><input type="checkbox" ${b.en?'checked':''} onchange="apiCall('update_eq_band','${tbl}',${idx},'en',this.checked?1:0)" class="accent-[#6D4AFF]"/></td><td class="p-1.5"><select onchange="apiCall('update_eq_band','${tbl}',${idx},'type',this.value)" class="rounded border border-[#E4DFFF] bg-[#FAF8FF] px-1 py-0.5 text-xs">${sel}</select></td><td class="p-1.5"><input type="number" value="${b.f0}" onchange="apiCall('update_eq_band','${tbl}',${idx},'f0',this.value)" class="w-16 rounded border border-[#E4DFFF] bg-[#FAF8FF] px-1 py-0.5 text-xs"/></td><td class="p-1.5"><input type="number" step="0.01" value="${b.q}" onchange="apiCall('update_eq_band','${tbl}',${idx},'q',this.value)" class="w-14 rounded border border-[#E4DFFF] bg-[#FAF8FF] px-1 py-0.5 text-xs"/></td><td class="p-1.5 ${gCls}"><input type="number" step="0.1" value="${Number(b.gain || 0).toFixed(2)}" onchange="apiCall('update_eq_band','${tbl}',${idx},'gain',this.value)" class="w-14 rounded border border-[#E4DFFF] bg-[#FAF8FF] px-1 py-0.5 text-xs ${gCls}"/></td><td class="p-1.5 text-[11px]">${b.note || ''}</td></tr>`;
    }).join('');
    if (data.pre_eq) document.getElementById('tbody-pre').innerHTML = mkEq('pre_eq', data.pre_eq);
    if (data.out_eq) document.getElementById('tbody-out').innerHTML = mkEq('out_eq', data.out_eq);
    if (data.am) {
      document.getElementById('tbody-am').innerHTML = data.am.map(r =>
        `<tr><td class="p-2 font-mono">${r[0]}</td><td class="p-2 font-semibold">${r[1]}</td><td class="p-2">${r[2]}</td><td class="p-2 text-[#6D4AFF] font-semibold">${r[3]}</td><td class="p-2 text-[#6B7280]">${r[4]}</td></tr>`
      ).join('');
    }
    if (data.ext) {
      document.getElementById('tbody-ext').innerHTML = data.ext.map((r, idx) =>
        `<tr><td class="p-1.5 font-mono">${r[0]}</td><td class="p-1.5 font-semibold">${r[1]}</td><td class="p-1.5">${r[2]}</td><td class="p-1.5"><input value="${String(r[3]).replace(/"/g,'&quot;')}" onchange="apiCall('update_ext_param',${idx},this.value)" class="w-full rounded border border-[#E4DFFF] bg-[#FAF8FF] px-1.5 py-0.5 text-xs text-[#1E1B4B]"/></td></tr>`
      ).join('');
    }
  }

  async function loadAudioVideoRta() {
    appendLog('[Audio/Video RTA] Đang mở hộp thoại chọn file ghi âm / video...');
    const res = await apiCall('load_audio_video_file');
    if (res && res.ok && Array.isArray(res.pts)) {
      micRtaPts = res.pts;
      drawWaveSound();
      appendLog(`[Audio/Video RTA] Đã phân tích phổ từ: ${res.filename} -> Tự động chạy phân tích AI...`);
      await runStep1();
    } else if (res && res.err) {
      appendLog(`[Audio/Video RTA Error] ${res.err}`);
    }
  }
  function onBackendState(st) {
    if (!st) return;
    const badge = document.getElementById('hdr-badge');
    if (st.connected) {
      badge.className = 'px-3.5 py-1.5 rounded-full text-xs font-semibold bg-[#E6FBF5] text-[#059669] border border-[#A7F3D0]';
      badge.textContent = st.status_text || 'Đã kết nối loa';
    } else {
      badge.className = 'px-3.5 py-1.5 rounded-full text-xs font-semibold bg-[#FEF3C7] text-[#B45309] border border-[#FDE68A]';
      badge.textContent = 'Chưa kết nối loa | Chế độ mô phỏng / xuất .INI';
    }
    const det = document.getElementById('lbl-detect');
    if (st.detect_text) det.textContent = st.detect_text;
    const ban = document.getElementById('banner-detect');
    if (st.connected) {
      ban.className = 'rounded-xl bg-[#E8F8F0] border border-[#A7F3D0] px-4 py-2.5 flex items-center justify-between';
      det.className = 'text-xs font-bold text-[#059669]';
    } else {
      ban.className = 'rounded-xl bg-[#FFF6E5] border border-[#FDE68A] px-4 py-2.5 flex items-center justify-between';
      det.className = 'text-xs font-bold text-[#B45309]';
    }
    if (st.ai_summary) document.getElementById('lbl-ai-summary').textContent = st.ai_summary;
    document.getElementById('btn-sync-chip').disabled = !st.connected || st.is_busy;
    document.getElementById('btn-cpu').disabled = !st.connected || st.is_busy;
    document.getElementById('btn-backup').disabled = !st.connected || st.is_busy;
    document.getElementById('btn-restore').disabled = !st.connected || st.is_busy;
    document.getElementById('btn-export-orig').disabled = !st.has_orig_chip || st.is_busy;
    const btnExpAi = document.getElementById('btn-export-ai');
    if (btnExpAi) btnExpAi.disabled = !st.has_ai_dsp || st.is_busy;
    document.getElementById('btn-step1').disabled = st.is_busy;
    const btnSbs = document.getElementById('btn-step-by-step');
    if (btnSbs) btnSbs.disabled = st.is_busy;
    document.getElementById('btn-step2').disabled = !(st.is_ai_proposed && !st.is_confirmed) || st.is_busy;
    document.getElementById('btn-step3').disabled = !(st.is_confirmed && st.connected) || st.is_busy;
    document.getElementById('btn-step4a').disabled = !st.is_confirmed || st.is_busy;
    document.getElementById('btn-step4b').disabled = !(st.is_confirmed && st.connected && st.has_tested_on_ram) || st.is_busy;
    const btnA = document.getElementById('btn-ab-a');
    const btnB = document.getElementById('btn-ab-b');
    btnA.disabled = !st.ab_ready || st.is_busy;
    btnB.disabled = !st.ab_ready || st.is_busy;
    btnA.classList.toggle('ring-2', st.ab_ready && st.ab_mode === 'A');
    btnA.classList.toggle('ring-[#6D4AFF]', st.ab_ready && st.ab_mode === 'A');
    btnB.classList.toggle('ring-2', st.ab_ready && st.ab_mode === 'B');
    btnB.classList.toggle('ring-[#6D4AFF]', st.ab_ready && st.ab_mode === 'B');
    if (st.current_profile) {
      const sel = document.getElementById('sel-profile');
      if (sel && sel.value !== st.current_profile) sel.value = st.current_profile;
    }
    if (st.profile_info) {
      const pinfo = document.getElementById('lbl-profile-info');
      if (pinfo) pinfo.textContent = st.profile_info;
    }
    if (st.ab_status) document.getElementById('lbl-ab-status').textContent = st.ab_status;
  }

  window.addEventListener('pywebviewready', async () => {
    const emptyRow = '<tr><td colspan="7" class="p-6 text-center text-[#8E8EA0]">Chưa có dữ liệu — Bấm <b>Bước 1: Phân tích</b> hoặc <b>Đọc từ chip</b> để hiển thị.</td></tr>';
    ['tbody-pre', 'tbody-out', 'tbody-am'].forEach(id => {
      const el = document.getElementById(id);
      if (el && !el.innerHTML.trim()) el.innerHTML = emptyRow;
    });
    const extEl = document.getElementById('tbody-ext');
    if (extEl && !extEl.innerHTML.trim()) {
      const defExt = [
        ['0xA4', '3-Band DRC + Limiter', 'Bật', 'fc1=180Hz, fc2=2500Hz | Low -6dB, Mid -3dB, Limiter -1.5dB'],
        ['0x99', 'MVBass', 'Tắt', 'Cutoff 85Hz, Intensity 15%'],
        ['0x9E', 'Harmonic Exciter', 'Tắt', 'Cutoff 3500Hz, Dry 85%, Wet 12%'],
        ['0x81', 'Noise Suppressor', 'Bật', 'Threshold -72dB, Ratio 3.0'],
      ];
      extEl.innerHTML = defExt.map((r, idx) =>
        `<tr><td class="p-1.5 font-mono">${r[0]}</td><td class="p-1.5 font-semibold">${r[1]}</td><td class="p-1.5">${r[2]}</td><td class="p-1.5"><input value="${r[3]}" onchange="apiCall('update_ext_param',${idx},this.value)" class="w-full rounded border border-[#E4DFFF] bg-[#FAF8FF] px-1.5 py-0.5 text-xs text-[#1E1B4B]"/></td></tr>`
      ).join('');
    }
    startWaveLoop();
    window.addEventListener('resize', drawWaveSound);
    const st = await apiCall('get_init_state');
    if (st) {
      const sel = document.getElementById('sel-profile');
      sel.innerHTML = st.profiles.map(p => `<option value="${p}">${p}</option>`).join('');
      sel.value = st.current_profile;
      document.getElementById('lbl-profile-info').textContent = st.profile_info;
      document.getElementById('inp-key').value = st.api_key || '';
      if (st.backend_state) onBackendState(st.backend_state);
    }
  }

  async function loadAudioVideoRta() {
    appendLog('[Audio/Video RTA] Đang mở hộp thoại chọn file ghi âm / video...');
    const res = await apiCall('load_audio_video_file');
    if (res && res.ok && Array.isArray(res.pts)) {
      micRtaPts = res.pts;
      drawWaveSound();
      appendLog(`[Audio/Video RTA] Đã phân tích phổ từ: ${res.filename} -> Tự động chạy phân tích AI...`);
      await runStep1();
    } else if (res && res.err) {
      appendLog(`[Audio/Video RTA Error] ${res.err}`);
    }
  });
</script>
</body>
</html>
"""


class ApiBridge:
    def __init__(self, app: MVSiliconAITunerApp):
        self.app = app

    def _push_js(self, js_code: str):
        if webview.windows:
            try:
                webview.windows[0].evaluate_js(js_code)
            except Exception:
                pass

    def _collect_state(self):
        a = self.app
        conn = a.board_connected
        return {
            "connected": conn,
            "is_busy": a.is_busy,
            "is_ai_proposed": a.is_ai_proposed,
            "is_confirmed": a.is_confirmed,
            "has_tested_on_ram": a.has_tested_on_ram,
            "has_orig_chip": bool(a.original_chip_dsp),
            "has_ai_dsp": bool(a.last_ai_dsp or a.is_ai_proposed),
            "ab_ready": bool(conn and a.is_confirmed and a.has_tested_on_ram and (a.original_raw_frames or a.last_backup_path)),
            "ab_mode": a.var_ab_mode.get(),
            "ab_status": a.lbl_ab_status.cget("text"),
            "detect_text": a.lbl_detect.cget("text"),
            "status_text": a.lbl_status.cget("text"),
            "ai_summary": a.lbl_ai_summary.cget("text"),
            "current_profile": a.var_profile.get(),
            "profile_info": a.lbl_profile_info.cget("text"),
        }

    def load_audio_video_file(self):
        from tkinter import filedialog
        import wave, subprocess, tempfile
        folder = filedialog.askdirectory(title="Chọn thư mục chứa file Audio / Video ghi âm tiếng loa")
        if not folder:
            return {"ok": False}
        exts = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".mp4", ".mov", ".mkv", ".avi")
        files = [os.path.join(folder, f) for f in sorted(os.listdir(folder)) if f.lower().endswith(exts)]
        if not files:
            return {"ok": False, "err": "Không tìm thấy file Audio/Video nào trong thư mục đã chọn."}
        n_fft = 4096
        hop = 2048
        win = np.hanning(n_fft)
        total_acc = np.zeros(n_fft // 2 + 1, dtype=np.float64)
        total_cnt = 0
        sr_ref = 44100
        used_files = []
        try:
            for path in files:
                wav_path = path
                tmp_wav = None
                try:
                    if not path.lower().endswith(".wav"):
                        fd, tmp_wav = tempfile.mkstemp(suffix=".wav")
                        os.close(fd)
                        r = subprocess.run(
                            ["ffmpeg", "-y", "-i", path, "-ac", "1", "-ar", "44100", "-f", "wav", tmp_wav],
                            capture_output=True, text=True, timeout=60
                        )
                        if r.returncode != 0:
                            continue
                        wav_path = tmp_wav
                    with wave.open(wav_path, "rb") as wf:
                        sr = wf.getframerate()
                        sr_ref = sr
                        n_ch = wf.getnchannels()
                        sw = wf.getsampwidth()
                        raw = wf.readframes(min(wf.getnframes(), sr * 20))
                    if sw == 2:
                        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                    elif sw == 1:
                        samples = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
                    else:
                        samples = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
                    if n_ch > 1:
                        samples = samples.reshape(-1, n_ch).mean(axis=1)
                    for i in range(0, max(1, len(samples) - n_fft), hop):
                        seg = samples[i:i + n_fft]
                        if len(seg) < n_fft:
                            break
                        spec = np.abs(np.fft.rfft(seg * win))
                        total_acc += spec ** 2
                        total_cnt += 1
                    used_files.append(os.path.basename(path))
                finally:
                    if tmp_wav and os.path.exists(tmp_wav):
                        try:
                            os.remove(tmp_wav)
                        except Exception:
                            pass
            if total_cnt == 0:
                return {"ok": False, "err": "Không đọc được dữ liệu âm thanh hợp lệ (nếu dùng MP3/MP4 cần cài ffmpeg, hoặc dùng file .WAV)."}
            psd = np.sqrt(total_acc / total_cnt)
            freqs = np.fft.rfftfreq(n_fft, 1.0 / sr_ref)
            pts = []
            band_freqs = np.geomspace(20.0, 20000.0, 31)
            ref_mask = (freqs >= 800.0) & (freqs <= 1200.0)
            ref_lvl = float(np.mean(psd[ref_mask])) if np.any(ref_mask) else float(np.mean(psd) + 1e-9)
            for f in band_freqs:
                lo, hi = f * 0.89, f * 1.12
                m = (freqs >= lo) & (freqs <= hi)
                val = float(np.mean(psd[m])) if np.any(m) else ref_lvl
                db = 20.0 * math.log10((val + 1e-9) / (ref_lvl + 1e-9))
                db = max(-18.0, min(18.0, db))
                pts.append({"f": round(float(f), 1), "db": round(db, 2)})
            self.app.mic_rta_data = pts
            return {"ok": True, "filename": f"{os.path.basename(folder)} ({len(used_files)} file)", "pts": pts}
        except Exception as e:
            return {"ok": False, "err": str(e)}

    def get_init_state(self):
        if os.path.isdir(GEMINI_PROFILE_DIR) and os.listdir(GEMINI_PROFILE_DIR):
            has_key = bool(self.app.var_apikey.get().strip())
            js_set = "document.getElementById('lbl-gemini-web').textContent = 'Đã sẵn sàng (Thành công)';"
            if not has_key:
                js_set += " document.getElementById('sel-prov').value = 'Gemini Web (Pro)';"
            self._push_js(js_set)
        return {
            "profiles": list(BOARD_PROFILES.keys()),
            "current_profile": self.app.var_profile.get(),
            "profile_info": self.app.lbl_profile_info.cget("text"),
            "api_key": self.app.var_apikey.get(),
            "backend_state": self._collect_state(),
        }

    def on_profile_change(self, profile_key: str):
        self.app.var_profile.set(profile_key)
        self.app._on_profile_change()
        sp = BOARD_SPEAKER_PROFILES.get(profile_key)
        if sp:
            tr, md, bs = sp["treble"], sp["mid"], sp["bass"]
            js = (
                f"document.getElementById('inp-tr').value={json.dumps(tr[0])};"
                f"document.getElementById('inp-tr-rng').value={json.dumps(tr[1])};"
                f"document.getElementById('inp-tr-w').value={json.dumps(tr[2])};"
                f"document.getElementById('inp-md').value={json.dumps(md[0])};"
                f"document.getElementById('inp-md-rng').value={json.dumps(md[1])};"
                f"document.getElementById('inp-md-w').value={json.dumps(md[2])};"
                f"document.getElementById('inp-bs').value={json.dumps(bs[0])};"
                f"document.getElementById('inp-bs-rng').value={json.dumps(bs[1])};"
                f"document.getElementById('inp-bs-w').value={json.dumps(bs[2])};"
            )
            self._push_js(js)
            short = BOARD_PROFILES[profile_key]["short_name"]
            self._push_log_js(f"[PROFILE] Đã nạp cấu hình củ loa cho {short}: {tr[0]}; {md[0]}; {bs[0]}")

    def bind_current_fw(self):
        self.app._bind_current_fw()

    def calc_volume(self, h: str, w: str, d: str):
        self.app.var_h.set(h)
        self.app.var_w.set(w)
        self.app.var_d.set(d)
        self.app._calc_volume()
        self._push_js(f"document.getElementById('inp-vol').value = {json.dumps(self.app.var_vol.get())};")

    def trigger_detect_once(self, conn_type: str, port: str):
        self.app.var_conn.set(conn_type)
        self.app.var_port.set(port)
        self.app._trigger_detect_once()

    def sync_from_chip(self):
        self.app._sync_from_chip()

    def read_sys_status(self):
        self.app._read_sys_status()

    def manual_backup(self):
        self.app._manual_backup()

    def restore_backup(self):
        self.app._restore_backup()

    def export_original_ini(self):
        self.app._export_original_ini()

    def export_ai_ini(self):
        self.app._export_ai_ini()

    def start_ai_analysis(self, payload: dict):
        self._apply_payload_to_app(payload)
        self.app._start_ai_thread()

    def _apply_payload_to_app(self, payload: dict):
        self.app.var_h.set(payload.get("h", "20"))
        self.app.var_w.set(payload.get("w", "35"))
        self.app.var_d.set(payload.get("d", "18"))
        self.app.var_vol.set(payload.get("vol", "12.60"))
        self.app.var_box_type.set(payload.get("box_type", "Thông hơi"))
        self.app.var_box_sub.set(payload.get("box_sub", "Thông hơi in3D"))
        self.app.var_tr_name.set(payload.get("tr_name", ""))
        self.app.var_tr_w.set(payload.get("tr_w", "40"))
        self.app.var_md_name.set(payload.get("md_name", ""))
        self.app.var_md_w.set(payload.get("md_w", "75"))
        self.app.var_bs_name.set(payload.get("bs_name", ""))
        self.app.var_bs_w.set(payload.get("bs_w", "65"))
        self.app.var_ch.set(payload.get("ch", "Kênh 1-2"))
        self.app.txt_goal.delete("1.0", "end")
        self.app.txt_goal.insert("1.0", payload.get("goal", ""))
        self.app.var_provider.set(payload.get("provider", "Codex (codex.fosta.app)"))
        self.app.var_model.set(payload.get("model", "gpt-6.2-sol"))
        self.app.var_apikey.set(payload.get("apikey", ""))

    def _push_step_progress(self, text: str):
        self._push_js(
            f"(() => {{ const el = document.getElementById('lbl-step-progress'); "
            f"if (el) {{ el.textContent = {json.dumps(text)}; el.classList.remove('hidden'); }} "
            f"const sum = document.getElementById('lbl-ai-summary'); if (sum) sum.textContent = {json.dumps(text)}; }})();"
        )

    def login_gemini_web(self):
        self._push_js("document.getElementById('lbl-gemini-web').textContent = 'Đang chờ đăng nhập...';")
        self._push_log_js("[Gemini Web] Đang mở trình duyệt (./gemini_profile) để đăng nhập Google...")
        def _worker():
            try:
                from playwright.sync_api import sync_playwright
                os.makedirs(GEMINI_PROFILE_DIR, exist_ok=True)
                with sync_playwright() as p:
                    ctx = None
                    for ch in ("chrome", "msedge", None):
                        try:
                            kw = {"headless": False, "ignore_default_args": ["--enable-automation"], "args": ["--disable-blink-features=AutomationControlled"]}
                            if ch:
                                kw["channel"] = ch
                            ctx = p.chromium.launch_persistent_context(GEMINI_PROFILE_DIR, **kw)
                            break
                        except Exception:
                            ctx = None
                    if ctx is None:
                        raise RuntimeError("Không thể khởi chạy trình duyệt Playwright.")
                    try:
                        page = ctx.pages[0] if ctx.pages else ctx.new_page()
                        page.goto("https://gemini.google.com/app", wait_until="domcontentloaded", timeout=60000)
                        for _ in range(180):
                            has_editor = page.locator("div[contenteditable='true']").count() > 0
                            has_signin = page.locator("a:has-text('Sign in'), button:has-text('Sign in'), a:has-text('Đăng nhập'), button:has-text('Đăng nhập')").count() > 0
                            if has_editor and not has_signin and "accounts.google.com" not in page.url:
                                break
                            time.sleep(1.0)
                        else:
                            raise RuntimeError("Chưa hoàn tất đăng nhập tài khoản Google (Gemini Pro).")
                        self._push_js("document.getElementById('lbl-gemini-web').textContent = 'Đã sẵn sàng (Thành công)'; document.getElementById('sel-prov').value = 'Gemini Web (Pro)';")
                        self._push_log_js("[Gemini Web] Đăng nhập tài khoản thành công! Đã chọn 'Gemini Web (Pro)' — bấm Thực hiện để AI tự xử lý.")
                        time.sleep(1.5)
                    finally:
                        ctx.close()
            except Exception as e:
                err_msg = str(e)
                self._push_js("document.getElementById('lbl-gemini-web').textContent = 'Lỗi đăng nhập';")
                self._push_log_js(f"[Gemini Web Error] {err_msg}")
        threading.Thread(target=_worker, daemon=True).start()

    def on_house_sound_change(self, house_sound: str):
        a = self.app
        a.var_house_sound = house_sound
        prof = a._get_profile()
        cfg = a._get_cfg()
        physics = compute_acoustic_physics(cfg)
        dsp_res = generate_offline_dsp(cfg, physics, prof)
        a.current_dsp = dsp_res
        a.is_ai_proposed = True
        a.is_confirmed = True
        a._update_all_tabs()
        self._push_tables_js()
        self._push_log_js(f"[Gu chất âm] Đã chuyển sang '{house_sound}' & cập nhật bảng EQ.")
        if a.board_connected:
            try:
                pkts = MVSiliconProtocol.build_profile_packets(dsp_res, prof)
                a._exchange_packets(pkts, read_size=16)
                a.has_tested_on_ram = True
                a.var_ab_mode.set("B")
                self._push_log_js(f"[RAM Draft] Đã nạp nháp '{house_sound}' vào RAM (chưa lưu Flash).")
            except Exception as e:
                err_msg = str(e)
                self._push_log_js(f"[RAM Draft Error] {err_msg}")
        self._push_js(f"onBackendState({json.dumps(self._collect_state())});")

    def realtime_band_ram(self, idx: int, val: str):
        a = self.app
        dsp = a.current_dsp
        if not dsp or "pre_eq" not in dsp or idx >= len(dsp["pre_eq"]):
            return
        try:
            g = round(float(val), 2)
            dsp["pre_eq"][idx]["gain"] = g
            dsp["pre_eq"][idx]["en"] = 1
            a._update_all_tabs()
            if a.board_connected and not a.is_busy:
                prof = a._get_profile()
                pkts = [p for p in MVSiliconProtocol.build_profile_packets(dsp, prof) if len(p) > 2 and p[2] == 0xA7]
                if pkts:
                    a._exchange_packets(pkts[:1], read_size=16)
                    self._push_js("document.getElementById('lbl-rt-ram').textContent = 'Realtime RAM: Đã đồng bộ';")
                    self._push_log_js(f"[Realtime RAM] Pre-EQ band {idx} = {g:+.1f} dB (chỉ gửi 0xA7)")
            else:
                self._push_js("document.getElementById('lbl-rt-ram').textContent = 'Chưa kết nối';")
        except Exception as e:
            err_msg = str(e)
            self._push_log_js(f"[Realtime RAM Error] {err_msg}")

    def analyze_all_modules(self):
        a = self.app
        prof = a._get_profile()
        inv = build_dsp_module_inventory(a.current_dsp, prof, a.board_connected)
        am_rows = [[m["reg"], m["name"], f"{m['hw_support']} / {m['status']}", m["current"], f"{m['decision']}: {m['reason']}"] for m in inv]
        self._push_js(f"renderDspTables({json.dumps({'am': am_rows})});")
        self._push_log_js(f"[Full DSP Inventory] Đã kiểm kê {len(inv)} module cho {prof['short_name']}.")

    def inspect_chip_deep(self):
        a = self.app
        if not a.board_connected or a.is_busy:
            self._push_log_js("[Chip Inspector] Chưa kết nối loa hoặc đang bận.")
            return
        prof = a._get_profile()
        self._push_log_js(f"[Chip Inspector] Đang quét sâu Read-only ({prof['short_name']})...")
        try:
            ctrls = [0x00, 0x02] + prof["backup_ctrls"]
            found = []
            for c in ctrls:
                resps = a._exchange_packets([MVSiliconProtocol.cmd_query(c)], read_size=128)
                fr = MVSiliconProtocol.extract_valid_frame(resps[0], c) if resps else None
                if fr:
                    found.append(f"0x{c:02X}({len(fr)}B)")
                time.sleep(0.04)
            self._push_log_js(f"[Chip Inspector] Hoàn tất: {len(found)}/{len(ctrls)} khối phản hồi: {', '.join(found)}")
        except Exception as e:
            err_msg = str(e)
            self._push_log_js(f"[Chip Inspector Error] {err_msg}")

    def knob_register_diff(self):
        a = self.app
        if not a.board_connected or a.is_busy:
            self._push_log_js("[Knob Diff] Chưa kết nối loa hoặc đang bận.")
            return
        prof = a._get_profile()
        try:
            snap = {}
            for c in prof["backup_ctrls"]:
                resps = a._exchange_packets([MVSiliconProtocol.cmd_query(c)], read_size=128)
                fr = MVSiliconProtocol.extract_valid_frame(resps[0], c) if resps else None
                if fr:
                    snap[c] = fr
                time.sleep(0.04)
            if not getattr(self, "_knob_snap", None):
                self._knob_snap = snap
                self._push_log_js(f"[Knob Diff] Đã chụp {len(snap)} thanh ghi. Hãy xoay núm rồi bấm lại nút để so sánh!")
            else:
                diffs = []
                for c, new_fr in snap.items():
                    old_fr = self._knob_snap.get(c)
                    if old_fr and old_fr != new_fr:
                        changed = [f"B{i}:{old_fr[i]:02X}->{new_fr[i]:02X}" for i in range(min(len(old_fr), len(new_fr))) if old_fr[i] != new_fr[i]]
                        diffs.append(f"0x{c:02X} [{', '.join(changed[:6])}]")
                self._knob_snap = None
                self._push_log_js("[Knob Diff] Thay đổi: " + (", ".join(diffs) if diffs else "Không có byte nào thay đổi."))
        except Exception as e:
            err_msg = str(e)
            self._push_log_js(f"[Knob Diff Error] {err_msg}")

    def update_effect_block(self, block: str, field: str, val: str):
        self._push_log_js(f"[Effect] {block}.{field} = {val}")

    def update_drc(self, payload: dict):
        a = self.app
        prof = a._get_profile()
        fc1 = int(payload.get("fc1", 180))
        fc2 = int(payload.get("fc2", 2500))
        if fc1 >= fc2:
            fc2 = fc1 + 200
        self._push_log_js(f"[0xA4 DRC] {prof['short_name']}: fc1={fc1}Hz, fc2={fc2}Hz (RAM-only)")

    def update_drc_cf(self, field: str, val: str):
        self._push_log_js(f"[0xA4 DRC] {field} = {val} Hz")

    def update_drc_band(self, band_idx: int, field: str, val: str):
        self._push_log_js(f"[0xA4 DRC] Band {band_idx}.{field} = {val}")

    def update_ext_param(self, idx: int, val: str):
        self._push_log_js(f"[Effect Edit] Khối #{idx} -> {val}")

    def update_eq_band(self, tbl: str, idx: int, field: str, val: str):
        dsp = self.app.current_dsp
        if not dsp or tbl not in dsp or idx >= len(dsp[tbl]):
            return
        try:
            dsp[tbl][idx][field] = int(float(val)) if field in ("f0", "en", "type") else round(float(val), 2)
            if field in ("f0", "q", "gain", "type"):
                dsp[tbl][idx]["en"] = 1
            self.app._update_all_tabs()
            self._push_log_js(f"[EQ Edit] {tbl}[{idx}].{field} = {dsp[tbl][idx][field]}")
        except Exception as e:
            err_msg = str(e)
            self._push_log_js(f"[EQ Edit Error] {err_msg}")

    def _push_log_js(self, msg: str):
        ts = time.strftime("%H:%M:%S")
        self._push_js(f"appendLog({json.dumps(f'[{ts}] {msg}')});")

    def _push_tables_js(self):
        a = self.app
        dsp = a.current_dsp
        if not dsp:
            return
        def _fmt_eq(bands):
            rows = []
            for b in bands:
                rows.append({
                    "band": f"f{int(b.get('band', 1)) - 1}",
                    "en": bool(b.get("enable", b.get("en", False))),
                    "type": b.get("type", 0),
                    "type_name": a.FILTER_NAMES.get(b.get("type", 0), str(b.get("type", 0))),
                    "f0": b.get("f0", 0),
                    "q": b.get("q", 0),
                    "gain": f"{float(b.get('gain_db', b.get('gain', 0.0))):+.2f}",
                    "note": b.get("note", ""),
                })
            return rows

        pre = _fmt_eq(dsp.get("pre_eq_bands") or dsp.get("pre_eq", []))
        out = _fmt_eq(dsp.get("out_eq_bands") or dsp.get("out_eq", []))
        am = [list(a.tree_am.item(i, "values")) for i in a.tree_am.get_children()]
        ext = [list(a.tree_ext.item(i, "values")) for i in a.tree_ext.get_children()]
        self._push_js(f"renderDspTables({json.dumps({'pre_eq': pre, 'out_eq': out, 'am': am, 'ext': ext})}); switchMainTab('effect', 0);")

    def run_step_by_step(self, payload: dict):
        a = self.app
        if a.is_busy:
            return
        self._apply_payload_to_app(payload)
        prof = a._get_profile()
        cfg = a._get_cfg()
        physics = compute_acoustic_physics(cfg)
        old_dsp = a.original_chip_dsp or a.current_dsp
        provider = a.var_provider.get()
        api_key = a.var_apikey.get()
        model_name = a.var_model.get()

        def _set_busy_js(busy: bool, msg: str):
            a._set_ui_busy(busy, msg)
            self._push_js(f"onBackendState({json.dumps(self._collect_state())});")

        m1 = "[1/4] Đang đọc thông số thùng/loa & file .INI nền tảng..."
        a.root.after(0, lambda: _set_busy_js(True, m1))
        self._push_step_progress(m1)
        self._push_log_js(m1)

        def _worker():
            try:
                ini_path = os.path.join(APP_DIR, prof["default_ini"])
                info1 = f"[1/4] Mạch: {prof['short_name']} | Template: {os.path.basename(ini_path)}"
                a.root.after(0, lambda s=info1: a._log(s))
                self._push_log_js(info1)
                time.sleep(0.15)

                m2 = "[2/4] Đang phân tích theo yêu cầu chất âm..."
                self._push_step_progress(m2)
                self._push_log_js(m2)
                try:
                    prompt = build_ai_prompt(cfg, physics, prof, old_dsp)
                    if provider == "Gemini Web (Pro)":
                        raw = call_gemini_web_playwright(prompt)
                    elif provider == "Gemini Pro (Trình duyệt)":
                        from tkinter import simpledialog
                        a.root.after(0, lambda p=prompt: (a.root.clipboard_clear(), a.root.clipboard_append(p)))
                        import webbrowser
                        webbrowser.open("https://gemini.google.com/app")
                        self._push_log_js("[AI] Đã mở Gemini Pro trên trình duyệt mặc định & copy Prompt vào Clipboard.")
                        holder = {"val": None}
                        evt = threading.Event()
                        def _ask_gp():
                            holder["val"] = simpledialog.askstring("Gemini Pro (Trình duyệt)", "Dán JSON kết quả từ Gemini Pro vào đây (Cancel để dùng Offline Engine):", parent=a.root)
                            evt.set()
                        a.root.after(0, _ask_gp)
                        evt.wait()
                        if not holder["val"] or not holder["val"].strip():
                            raise RuntimeError("Người dùng hủy Gemini Pro Trình duyệt.")
                        raw = _extract_json_object(holder["val"])
                    else:
                        raw = call_ai_api(provider, api_key, model_name, prompt)
                    dsp_result = validate_and_sanitize_dsp(raw, cfg, physics, prof)
                    self._push_log_js("[2/4] AI phân tích thành công.")
                except Exception as e:
                    err_msg = str(e)
                    dsp_result = generate_offline_dsp(cfg, physics, prof)
                    dsp_result["analysis"] = f"[Offline Fallback do lỗi API: {err_msg}] " + dsp_result.get("analysis", "")
                    self._push_log_js(f"[2/4] API lỗi ({err_msg}) -> Đã dùng Offline Acoustic Engine.")

                m3 = "[3/4] Đang xác nhận & đổ cấu hình lên bảng tham số..."
                self._push_step_progress(m3)
                self._push_log_js(m3)

                def _apply_step3(res=dsp_result):
                    a.last_ai_dsp = json.loads(json.dumps(res))
                    a.current_dsp = res
                    a.is_ai_proposed = True
                    a.is_confirmed = True
                    a.has_tested_on_ram = False
                    a._update_all_tabs()
                    self._push_tables_js()
                    a._log("[3/4] Đã xác nhận & cập nhật bảng Audio Module / Audio Effect.")

                a.root.after(0, _apply_step3)
                time.sleep(0.2)

                if a.board_connected:
                    self._push_step_progress("[4/4] Đang tự sao lưu bản gốc từ chip...")
                    try:
                        a._backup_from_board(prefix=f"step_auto_{prof['short_name']}")
                    except Exception as e_bk:
                        err_bk = str(e_bk)
                        self._push_log_js(f"[4/4] Cảnh báo sao lưu chip: {err_bk}")

                m4 = "[4/4] Hoàn tất — Sẵn sàng xuất .INI (hoặc nạp thử RAM / A-B nếu đã kết nối chip)."
                self._push_step_progress(m4)
                self._push_log_js(m4)
                a.root.after(0, lambda m=m4: (a._log(m), _set_busy_js(False, m)))
            except Exception as e:
                err_msg = str(e)
                self._push_log_js(f"LỖI TỪNG BƯỚC: {err_msg}")
                a.root.after(0, lambda m=err_msg: (a._log(f"LỖI TỪNG BƯỚC: {m}"), _set_busy_js(False, f"Lỗi: {m}")))

        threading.Thread(target=_worker, daemon=True).start()

    def confirm_new_config(self):
        self.app._confirm_new_config()

    def apply_to_board(self, ch: str):
        self.app.var_ch.set(ch)
        self.app._apply_to_board()

    def switch_ab_ram(self, mode: str, ch: str):
        self.app.var_ch.set(ch)
        self.app._switch_ab_ram(mode)

    def export_to_ini(self):
        self.app._export_to_ini()

    def save_flash(self):
        self.app._save_flash()

    def send_raw_hex_cmd(self, hex_str: str):
        self.app.var_raw_cmd.set(hex_str)
        self.app._send_raw_hex_cmd()

    def save_log_file(self, _text: str):
        self.app._save_log_file()


if __name__ == "__main__":
    app_holder = {}
    ready_evt = threading.Event()

    def _tk_thread():
        r = tk.Tk()
        r.withdraw()
        app_holder["app"] = MVSiliconAITunerApp(r)
        ready_evt.set()
        r.mainloop()

    threading.Thread(target=_tk_thread, daemon=True).start()
    ready_evt.wait()
    bridge = ApiBridge(app_holder["app"])
    app_holder["app"].ui_bridge = bridge
    app_holder["app"]._bridge = bridge
    webview.create_window(
        "ANX MVSilicon AI DSP Studio",
        html=HTML_UI,
        js_api=bridge,
        width=1420,
        height=900,
        min_size=(1180, 760),
    )
    webview.start()