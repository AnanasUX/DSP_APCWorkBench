package com.anx.mvsilicondsp

import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.pow
import kotlin.math.roundToInt

data class BoardProfile(
    val key: String,
    val shortName: String,
    val defaultIni: String,
    val supportsFloatEq: Boolean,
    val supports3BandDrc: Boolean,
    val exciterMinHz: Int,
    val backupCtrls: List<Int>
)

data class AcousticPhysics(
    val volL: Double,
    val fHpfHz: Int,
    val baffleStepHz: Int,
    val standingWaveHz: Int
)

object MvsiliconProtocol {
    val PROFILE_T1PLUS = BoardProfile(
        key = "Mạch T1plus (ACPWorkbench_V2.44.2.exe)",
        shortName = "T1plus",
        defaultIni = "ACPWorkbench_t1_plus.ini",
        supportsFloatEq = false,
        supports3BandDrc = false,
        exciterMinHz = 1000,
        backupCtrls = listOf(0x04, 0x09, 0x0A, 0x81, 0x97, 0x99, 0x9E, 0x9F, 0xA4, 0xA7, 0xA8, 0xB1)
    )

    val PROFILE_NS140 = BoardProfile(
        key = "Mạch NS140ver2 (ACPWorkbench.exe V2.39.9)",
        shortName = "NS140ver2",
        defaultIni = "ACPWorkbench_ns140.ini",
        supportsFloatEq = true,
        supports3BandDrc = true,
        exciterMinHz = 300,
        backupCtrls = listOf(
            0x04, 0x09, 0x0A, 0x81, 0x92, 0x97, 0x98, 0x99, 0x9C,
            0x9E, 0x9F, 0xA4, 0xA7, 0xA8, 0xB1, 0xBD, 0xBE, 0xBF, 0xC0
        )
    )

    val HOUSE_SOUND_PRESETS = mapOf(
        "Harman Target" to "Harman In-Room (-0.8dB/oct tilt, cân bằng tự nhiên)",
        "B&O" to "B&O (55-85Hz +2.5dB, 150-250Hz -2dB, 10-14kHz +2.5dB, Exciter 12%)",
        "JBL" to "JBL Signature (50-75Hz +4dB, 300-500Hz -1.5dB, 8-12kHz +1.8dB, VBass 30%)",
        "Marshall" to "Marshall (60-90Hz +2dB, 160-300Hz +1.8dB, 800-2kHz +1.5dB, 5-7kHz -1.8dB)",
        "Bose" to "Bose (55-110Hz +3dB, 1.5-3kHz +1dB, 4-8kHz -2dB, Dynamic Loudness)",
        "B&W" to "Bowers & Wilkins (50-80Hz +1.8dB, 120-250Hz -1.5dB, 6-12kHz +2.2dB)",
        "Devialet" to "Devialet (45-65Hz +4dB + HPF 42Hz LR4, 120-220Hz -2dB, Noise Gate -72dB)"
    )

    fun buildPacket(ctrl: Int, data: ByteArray = byteArrayOf()): ByteArray {
        val out = ByteArray(5 + data.size)
        out[0] = 0xA5.toByte()
        out[1] = 0x5A.toByte()
        out[2] = (ctrl and 0xFF).toByte()
        out[3] = (data.size and 0xFF).toByte()
        System.arraycopy(data, 0, out, 4, data.size)
        out[out.size - 1] = 0x16.toByte()
        return out
    }

    fun cmdHandshake(): ByteArray = buildPacket(0x00)
    fun cmdQuery(ctrl: Int): ByteArray = buildPacket(ctrl)
    fun cmdSaveFlash(): ByteArray = buildPacket(0xFD)

    fun extractValidFrame(raw: ByteArray?, expectedCtrl: Int): ByteArray? {
        if (raw == null || raw.size < 5) return null
        for (i in 0..raw.size - 5) {
            if (raw[i] == 0xA5.toByte() && raw[i + 1] == 0x5A.toByte()) {
                val ctrl = raw[i + 2].toInt() and 0xFF
                val len = raw[i + 3].toInt() and 0xFF
                val end = i + 4 + len
                if (ctrl == (expectedCtrl and 0xFF) && end < raw.size && raw[end] == 0x16.toByte()) {
                    return raw.copyOfRange(i, end + 1)
                }
            }
        }
        return null
    }

    fun detectProfileFromFw(fwFrame: ByteArray): BoardProfile {
        if (fwFrame.size >= 11) {
            val major = fwFrame[5].toInt() and 0xFF
            val minor = fwFrame[6].toInt() and 0xFF
            val libMajor = fwFrame[8].toInt() and 0xFF
            val libMinor = fwFrame[9].toInt() and 0xFF
            if (major < 1) {
                return if (libMajor > 3 || (libMajor == 3 && libMinor >= 3)) PROFILE_NS140 else PROFILE_T1PLUS
            }
            if (major == 2 && minor in 26..39) return PROFILE_NS140
            if ((major == 2 && minor >= 40) || major > 2 || major < 2) return PROFILE_T1PLUS
        } else if (fwFrame.size >= 7) {
            val major = fwFrame[5].toInt() and 0xFF
            val minor = fwFrame[6].toInt() and 0xFF
            if (major == 2 && minor in 26..39) return PROFILE_NS140
            if ((major == 2 && minor >= 40) || major > 2 || major < 2) return PROFILE_T1PLUS
        }
        return PROFILE_NS140
    }

    fun computeAcousticPhysics(hCm: Double, wCm: Double, dCm: Double, volL: Double): AcousticPhysics {
        val vol = if (volL > 0) volL else maxOf(0.5, (hCm * wCm * dCm) / 1000.0)
        val fHpf = (58.0 * (10.0 / vol).pow(0.25)).roundToInt().coerceIn(35, 85)
        val baffle = (11500.0 / maxOf(10.0, wCm)).roundToInt()
        val sw = (17150.0 / maxOf(10.0, maxOf(hCm, dCm))).roundToInt()
        return AcousticPhysics(
            volL = (vol * 100.0).roundToInt() / 100.0,
            fHpfHz = fHpf,
            baffleStepHz = baffle,
            standingWaveHz = sw
        )
    }

    fun computeAutoPeqFromRta(rtaPoints: List<Pair<Double, Double>>, hpfHz: Int = 50): JSONArray {
        if (rtaPoints.isEmpty()) return JSONArray()
        val midVals = rtaPoints.filter { it.first in 700.0..1800.0 }.map { it.second }
        val refSpl = if (midVals.isNotEmpty()) midVals.average() else rtaPoints.map { it.second }.average()

        data class Cand(val prio: Int, val mag: Double, val hz: Double, val q: Double, val gain: Double, val note: String)
        val cands = mutableListOf<Cand>()
        for ((hz, db) in rtaPoints) {
            if (hz < maxOf(35.0, hpfHz.toDouble()) || hz > 12500.0) continue
            val target = if (hz < 100.0) 2.5 else if (hz in 4500.0..6000.0) -1.5 else 0.0
            val diff = (db - refSpl) - target
            if (diff > 1.5) {
                val g = maxOf(-6.0, kotlin.math.round(-diff * 0.8 * 10.0) / 10.0)
                val q = minOf(6.0, maxOf(2.2, kotlin.math.round((2.2 + kotlin.math.abs(diff) * 0.5) * 100.0) / 100.0))
                cands.add(Cand(0, kotlin.math.abs(diff), hz, q, g, "RTA cắt đỉnh (${hz.toInt()}Hz)"))
            } else if (diff < -1.5) {
                val g = minOf(3.5, kotlin.math.round(-diff * 0.6 * 10.0) / 10.0)
                cands.add(Cand(1, kotlin.math.abs(diff), hz, 1.2, g, "RTA bù hụt (${hz.toInt()}Hz)"))
            }
        }
        cands.sortWith(compareBy<Cand> { it.prio }.thenByDescending { it.mag })
        val out = JSONArray()
        val freqs = mutableListOf<Double>()
        for (c in cands) {
            if (freqs.any { kotlin.math.abs(kotlin.math.ln(c.hz / it) / kotlin.math.ln(2.0)) < 0.35 }) continue
            freqs.add(c.hz)
            out.put(JSONObject().put("band", out.length()).put("en", 1).put("type", 0).put("f0", c.hz.toInt()).put("q", c.q).put("gain", c.gain).put("note", c.note))
            if (out.length() >= 5) break
        }
        return out
    }

    fun generateOfflineDsp(physics: AcousticPhysics, profile: BoardProfile): JSONObject {
        val preEq = JSONArray().apply {
            put(JSONObject().put("band", 0).put("en", 1).put("type", 0).put("f0", 185).put("q", 3.5).put("gain", -2.5).put("note", "Cắt đỉnh ù thùng (140-240Hz)"))
            put(JSONObject().put("band", 1).put("en", 1).put("type", 0).put("f0", 68).put("q", 1.1).put("gain", 2.5).put("note", "Lực Sub-Bass (60-85Hz)"))
            put(JSONObject().put("band", 2).put("en", 1).put("type", 0).put("f0", 1500).put("q", 1.2).put("gain", 1.5).put("note", "Ngọt rõ lời Mid"))
            put(JSONObject().put("band", 3).put("en", 1).put("type", 0).put("f0", 5200).put("q", 2.5).put("gain", -1.8).put("note", "Dịu vùng chói gắt (4.5-6kHz)"))
        }
        val outEq = JSONArray().apply {
            put(JSONObject().put("band", 0).put("en", 1).put("type", 4).put("f0", physics.fHpfHz).put("q", 0.71).put("gain", 0.0).put("note", "HPF LR4 bảo vệ Sub"))
            put(JSONObject().put("band", 1).put("en", 1).put("type", 3).put("f0", 180).put("q", 0.71).put("gain", 0.0).put("note", "LPF LR4 cắt Sub (180Hz)"))
            put(JSONObject().put("band", 2).put("en", 1).put("type", 4).put("f0", 180).put("q", 0.71).put("gain", 0.0).put("note", "HPF LR4 Mid+Treble (180Hz)"))
        }
        return JSONObject()
            .put("analysis", "[Offline Acoustic Engine - ${profile.shortName}] HPF ${physics.fHpfHz}Hz, Baffle ${physics.baffleStepHz}Hz, Sóng đứng ${physics.standingWaveHz}Hz")
            .put("pre_eq", preEq)
            .put("out_eq", outEq)
            .let { validateAndSanitizeDsp(it) }
    }

    fun validateAndSanitizeDsp(dsp: JSONObject): JSONObject {
        var maxBoost = 0.0
        for (key in listOf("pre_eq", "out_eq")) {
            val arr = dsp.optJSONArray(key) ?: continue
            for (i in 0 until arr.length()) {
                val b = arr.optJSONObject(i) ?: continue
                if (b.optInt("en", 0) == 1) {
                    var g = b.optDouble("gain", 0.0)
                    val q = b.optDouble("q", 1.0)
                    if (g > 4.0 && q < 2.0) {
                        g = 4.0
                        b.put("gain", g)
                    }
                    if (g > maxBoost) maxBoost = g
                }
            }
        }
        val headroomDb = -maxOf(3.0, minOf(6.0, kotlin.math.round((maxBoost + 1.0) * 10.0) / 10.0))
        dsp.put("headroom_db", headroomDb)
        dsp.put("noise_gate_db", -72)
        dsp.put("gain_staging_note", "Headroom: $headroomDb dBFS (Max Boost +${"%.1f".format(maxBoost)} dB) | Noise Gate: -72 dB")
        return dsp
    }

    fun toHexString(bytes: ByteArray): String = bytes.joinToString(" ") { "%02X".format(it) }
}
