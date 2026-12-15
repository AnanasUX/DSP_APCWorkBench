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

    fun generateOfflineDsp(physics: AcousticPhysics, profile: BoardProfile): JSONObject {
        val preEq = JSONArray().apply {
            put(JSONObject().put("band", 0).put("en", 1).put("type", 4).put("f0", physics.fHpfHz).put("q", 0.71).put("gain", 0.0).put("note", "HPF bảo vệ Bass"))
            put(JSONObject().put("band", 1).put("en", 1).put("type", 1).put("f0", physics.baffleStepHz).put("q", 0.71).put("gain", -1.5).put("note", "Baffle Step"))
            put(JSONObject().put("band", 2).put("en", 1).put("type", 0).put("f0", physics.standingWaveHz).put("q", 4.0).put("gain", -2.5).put("note", "Triệt sóng đứng"))
        }
        val outEq = JSONArray().apply {
            put(JSONObject().put("band", 0).put("en", 1).put("type", 0).put("f0", 65).put("q", 1.2).put("gain", 1.5).put("note", "Bass lực & chắc"))
            put(JSONObject().put("band", 1).put("en", 1).put("type", 0).put("f0", 1200).put("q", 1.0).put("gain", 1.0).put("note", "Mid ngọt rõ lời"))
            put(JSONObject().put("band", 2).put("en", 1).put("type", 2).put("f0", 8000).put("q", 0.71).put("gain", 1.5).put("note", "Treble sáng thoáng"))
        }
        return JSONObject()
            .put("analysis", "[Offline Acoustic Engine - ${profile.shortName}] HPF ${physics.fHpfHz}Hz, Baffle ${physics.baffleStepHz}Hz, Sóng đứng ${physics.standingWaveHz}Hz")
            .put("pre_eq", preEq)
            .put("out_eq", outEq)
    }

    fun toHexString(bytes: ByteArray): String = bytes.joinToString(" ") { "%02X".format(it) }
}
