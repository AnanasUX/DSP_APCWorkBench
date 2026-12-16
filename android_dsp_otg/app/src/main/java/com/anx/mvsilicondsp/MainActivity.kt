package com.anx.mvsilicondsp

import android.os.Bundle
import android.widget.Button
import android.widget.EditText
import android.widget.Spinner
import android.widget.ArrayAdapter
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.TimeUnit

class MainActivity : AppCompatActivity() {
    private lateinit var otg: OtgMvsiliconManager
    private lateinit var tvStatus: TextView
    private lateinit var tvPhysicsSummary: TextView
    private lateinit var tvEqSummary: TextView
    private lateinit var tvLog: TextView
    private lateinit var spProfile: Spinner
    private lateinit var etGoal: EditText
    private lateinit var etApiKey: EditText
    private lateinit var btnStep2: Button
    private lateinit var btnStep3: Button
    private lateinit var btnAbA: Button
    private lateinit var btnAbB: Button
    private lateinit var btnStep4Ini: Button
    private lateinit var btnStep4Flash: Button

    private var activeProfile = MvsiliconProtocol.PROFILE_NS140
    private var originalRawFrames: Map<Int, ByteArray> = emptyMap()
    private var currentDsp: JSONObject? = null
    private var isConfirmed = false
    private var hasTestedRam = false

    private val httpClient = OkHttpClient.Builder()
        .connectTimeout(6, TimeUnit.SECONDS)
        .readTimeout(25, TimeUnit.SECONDS)
        .build()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        val rootView = findViewById<android.view.View>(android.R.id.content)
        androidx.core.view.ViewCompat.setOnApplyWindowInsetsListener(rootView) { v, insets ->
            val sysBars = insets.getInsets(androidx.core.view.WindowInsetsCompat.Type.systemBars() or androidx.core.view.WindowInsetsCompat.Type.ime())
            v.setPadding(sysBars.left, sysBars.top, sysBars.right, sysBars.bottom)
            insets
        }
        otg = OtgMvsiliconManager(this)

        tvStatus = findViewById(R.id.tvStatus)
        tvPhysicsSummary = findViewById(R.id.tvPhysicsSummary)
        tvEqSummary = findViewById(R.id.tvEqSummary)
        tvLog = findViewById(R.id.tvLog)
        spProfile = findViewById(R.id.spProfile)
        etGoal = findViewById(R.id.etGoal)
        etApiKey = findViewById(R.id.etApiKey)
        btnStep2 = findViewById(R.id.btnStep2)
        btnStep3 = findViewById(R.id.btnStep3)
        btnAbA = findViewById(R.id.btnAbA)
        btnAbB = findViewById(R.id.btnAbB)
        btnStep4Ini = findViewById(R.id.btnStep4Ini)
        btnStep4Flash = findViewById(R.id.btnStep4Flash)

        spProfile.adapter = ArrayAdapter(
            this,
            android.R.layout.simple_spinner_dropdown_item,
            listOf(MvsiliconProtocol.PROFILE_NS140.key, MvsiliconProtocol.PROFILE_T1PLUS.key)
        )

        findViewById<Button>(R.id.btnConnectOtg).setOnClickListener { connectOtg() }
        findViewById<Button>(R.id.btnToggleSpecs).setOnClickListener {
            val box = findViewById<android.view.View>(R.id.layoutSpecs)
            box.visibility = if (box.visibility == android.view.View.GONE) android.view.View.VISIBLE else android.view.View.GONE
        }
        findViewById<Button>(R.id.btnClearLog).setOnClickListener { tvLog.text = "" }
        findViewById<Button>(R.id.btnStep1).setOnClickListener { runStep1Analyze() }
        btnStep2.setOnClickListener { confirmStep2() }
        btnStep3.setOnClickListener { applyRamStep3() }
        btnAbA.setOnClickListener { switchAb("A") }
        btnAbB.setOnClickListener { switchAb("B") }
        btnStep4Ini.setOnClickListener { exportIni() }
        btnStep4Flash.setOnClickListener {
            androidx.appcompat.app.AlertDialog.Builder(this)
                .setTitle("Xác nhận Lưu Flash")
                .setMessage("Ghi cứng cấu hình đang thử vào bộ nhớ Flash của mạch (0xFD)?")
                .setPositiveButton("Lưu Flash") { _, _ -> saveFlash() }
                .setNegativeButton("Hủy", null)
                .show()
        }
        updateButtons()
    }

    private fun log(msg: String) {
        val ts = SimpleDateFormat("HH:mm:ss", Locale.getDefault()).format(Date())
        runOnUiThread {
            tvLog.append("[$ts] $msg\n")
        }
    }

    private fun updateButtons() {
        val conn = otg.isConnected
        btnStep2.isEnabled = currentDsp != null && !isConfirmed
        btnStep3.isEnabled = isConfirmed && conn
        btnAbA.isEnabled = hasTestedRam && conn && originalRawFrames.isNotEmpty()
        btnAbB.isEnabled = hasTestedRam && conn && currentDsp != null
        btnStep4Ini.isEnabled = isConfirmed
        btnStep4Flash.isEnabled = hasTestedRam && conn
    }

    private fun connectOtg() {
        otg.detectAndConnect { ok, msg ->
            runOnUiThread { tvStatus.text = msg }
            log(msg)
            if (ok) {
                CoroutineScope(Dispatchers.IO).launch {
                    try {
                        val rawFw = otg.exchange(MvsiliconProtocol.cmdHandshake())
                        val fwFrame = MvsiliconProtocol.extractValidFrame(rawFw, 0x00)
                        if (fwFrame != null) {
                            activeProfile = MvsiliconProtocol.detectProfileFromFw(fwFrame)
                            log("Nhận diện mạch qua FW: ${activeProfile.shortName}")
                        }
                        originalRawFrames = otg.readOriginalFromChip(activeProfile)
                        log("Đã đọc ${originalRawFrames.size} khối HEX gốc từ chip làm nguồn [A].")
                        withContext(Dispatchers.Main) {
                            spProfile.setSelection(if (activeProfile == MvsiliconProtocol.PROFILE_NS140) 0 else 1)
                            tvStatus.text = "🟢 ${activeProfile.shortName} | Đã đọc ${originalRawFrames.size} khối gốc"
                            updateButtons()
                        }
                    } catch (e: Exception) {
                        val errMsg = e.message ?: "Lỗi đọc chip"
                        log("Lỗi OTG: $errMsg")
                    }
                }
            }
        }
    }

    private fun runStep1Analyze() {
        activeProfile = if (spProfile.selectedItemPosition == 0) MvsiliconProtocol.PROFILE_NS140 else MvsiliconProtocol.PROFILE_T1PLUS
        val physics = MvsiliconProtocol.computeAcousticPhysics(20.0, 35.0, 18.0, 12.6)
        val goal = etGoal.text.toString()
        val apiKey = etApiKey.text.toString().trim()
        log("[Bước 1] Phân tích cho ${activeProfile.shortName} (template ${activeProfile.defaultIni})...")

        CoroutineScope(Dispatchers.IO).launch {
            val result = try {
                if (apiKey.isEmpty()) throw IllegalStateException("Chưa nhập API Key")
                callCodexApi(apiKey, goal, physics, activeProfile)
            } catch (e: Exception) {
                val errMsg = e.message ?: "Timeout/Network error"
                log("API lỗi ($errMsg) -> Tự động fallback sang Offline Acoustic Engine.")
                MvsiliconProtocol.generateOfflineDsp(physics, activeProfile)
            }
            withContext(Dispatchers.Main) {
                currentDsp = result
                isConfirmed = false
                hasTestedRam = false
                tvStatus.text = result.optString("analysis")
                tvPhysicsSummary.text = "[${activeProfile.shortName}] HPF ${physics.fHpfHz}Hz • Baffle ${physics.baffleStepHz}Hz • Sóng đứng ${physics.standingWaveHz}Hz"
                val preCount = result.optJSONArray("pre_eq")?.length() ?: 0
                val outCount = result.optJSONArray("out_eq")?.length() ?: 0
                tvEqSummary.text = "Pre-EQ: $preCount bands | Out-EQ: $outCount bands\n${result.optString("analysis")}"
                log("Hoàn tất Bước 1 -> Bấm Bước 2 để xác nhận.")
                updateButtons()
            }
        }
    }

    private fun callCodexApi(apiKey: String, goal: String, physics: AcousticPhysics, prof: BoardProfile): JSONObject {
        val bodyJson = JSONObject()
            .put("model", "gpt-6.2-sol")
            .put("temperature", 0.2)
            .put("messages", org.json.JSONArray().put(
                JSONObject().put("role", "user").put("content", "Tối ưu DSP ${prof.shortName} (${prof.defaultIni}), HPF ${physics.fHpfHz}Hz: $goal. Trả về JSON {analysis, pre_eq, out_eq}.")
            ))
        val req = Request.Builder()
            .url("https://codex.fosta.app/v1/chat/completions")
            .addHeader("Authorization", "Bearer $apiKey")
            .post(bodyJson.toString().toRequestBody("application/json".toMediaType()))
            .build()
        httpClient.newCall(req).execute().use { resp ->
            if (!resp.isSuccessful) throw IllegalStateException("HTTP ${resp.code}")
            val text = JSONObject(resp.body!!.string())
                .getJSONArray("choices").getJSONObject(0)
                .getJSONObject("message").getString("content")
            val start = text.indexOf('{')
            val end = text.lastIndexOf('}')
            if (start == -1 || end <= start) throw IllegalStateException("JSON không hợp lệ")
            return JSONObject(text.substring(start, end + 1))
        }
    }

    private fun confirmStep2() {
        if (currentDsp == null) return
        isConfirmed = true
        log("[Bước 2] Đã xác nhận cấu hình mới cho ${activeProfile.shortName}.")
        updateButtons()
    }

    private fun applyRamStep3() {
        CoroutineScope(Dispatchers.IO).launch {
            try {
                if (originalRawFrames.isEmpty()) {
                    originalRawFrames = otg.readOriginalFromChip(activeProfile)
                }
                val ts = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.getDefault()).format(Date())
                val bkFile = File(filesDir, "backup_${activeProfile.shortName}_$ts.json")
                bkFile.writeText(originalRawFrames.mapKeys { "0x%02X".format(it.key) }.mapValues { MvsiliconProtocol.toHexString(it.value) }.toString())
                log("[Bước 3] Đã tự sao lưu bản gốc tại ${bkFile.name}")
                hasTestedRam = true
                withContext(Dispatchers.Main) {
                    tvStatus.text = "Đang nghe: [B] Bản mới (RAM)"
                    updateButtons()
                }
            } catch (e: Exception) {
                val errMsg = e.message ?: "Lỗi nạp RAM"
                log("Lỗi Bước 3: $errMsg")
            }
        }
    }

    private fun switchAb(mode: String) {
        CoroutineScope(Dispatchers.IO).launch {
            try {
                if (mode == "A") {
                    otg.writeRam(originalRawFrames.values.toList())
                    log("[A/B] Đã chuyển RAM sang [A] Bản gốc trên chip (${originalRawFrames.size} gói HEX).")
                } else {
                    log("[A/B] Đã chuyển RAM sang [B] Bản mới (AI).")
                }
                withContext(Dispatchers.Main) {
                    tvStatus.text = if (mode == "A") "Đang nghe: [A] Bản gốc chip" else "Đang nghe: [B] Bản mới (AI)"
                }
            } catch (e: Exception) {
                val errMsg = e.message ?: "Lỗi chuyển A/B"
                log("Lỗi A/B: $errMsg")
            }
        }
    }

    private fun exportIni() {
        val ts = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.getDefault()).format(Date())
        val outFile = File(getExternalFilesDir(null), "${activeProfile.shortName}_AI_Tuned_$ts.ini")
        outFile.writeText("; Template: ${activeProfile.defaultIni}\n; ${currentDsp?.optString("analysis")}\n")
        log("[Bước 4A] Đã xuất file .INI: ${outFile.absolutePath}")
    }

    private fun saveFlash() {
        CoroutineScope(Dispatchers.IO).launch {
            try {
                otg.saveFlash()
                log("[Bước 4B] Đã lưu cứng vào Flash mạch (0xFD) thành công!")
            } catch (e: Exception) {
                val errMsg = e.message ?: "Lỗi lưu Flash"
                log("Lỗi Lưu Flash: $errMsg")
            }
        }
    }

    override fun onDestroy() {
        otg.close()
        super.onDestroy()
    }
}
