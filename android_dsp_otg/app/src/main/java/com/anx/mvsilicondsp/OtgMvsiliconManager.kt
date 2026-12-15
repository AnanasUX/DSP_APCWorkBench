package com.anx.mvsilicondsp

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.usb.UsbDevice
import android.hardware.usb.UsbManager
import android.os.Build
import com.hoho.android.usbserial.driver.UsbSerialPort
import com.hoho.android.usbserial.driver.UsbSerialProber
import java.io.IOException

class OtgMvsiliconManager(private val context: Context) {
    companion object {
        const val ACTION_USB_PERMISSION = "com.anx.mvsilicondsp.USB_PERMISSION"
    }

    private val usbManager = context.getSystemService(Context.USB_SERVICE) as UsbManager
    private var serialPort: UsbSerialPort? = null

    val isConnected: Boolean
        get() = serialPort != null

    fun detectAndConnect(onResult: (Boolean, String) -> Unit) {
        val drivers = UsbSerialProber.getDefaultProber().findAllDrivers(usbManager)
        if (drivers.isEmpty()) {
            onResult(false, "Chưa phát hiện thiết bị USB OTG")
            return
        }
        val driver = drivers[0]
        val device = driver.device
        if (!usbManager.hasPermission(device)) {
            requestPermission(device) { granted ->
                if (granted) openPort(driver.ports[0], onResult)
                else onResult(false, "Người dùng từ chối quyền USB OTG")
            }
        } else {
            openPort(driver.ports[0], onResult)
        }
    }

    private fun requestPermission(device: UsbDevice, callback: (Boolean) -> Unit) {
        val flags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) PendingIntent.FLAG_MUTABLE else 0
        val pi = PendingIntent.getBroadcast(context, 0, Intent(ACTION_USB_PERMISSION), flags)
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(ctx: Context?, intent: Intent?) {
                if (intent?.action == ACTION_USB_PERMISSION) {
                    context.unregisterReceiver(this)
                    val granted = intent.getBooleanExtra(UsbManager.EXTRA_PERMISSION_GRANTED, false)
                    callback(granted)
                }
            }
        }
        context.registerReceiver(receiver, IntentFilter(ACTION_USB_PERMISSION))
        usbManager.requestPermission(device, pi)
    }

    private fun openPort(port: UsbSerialPort, onResult: (Boolean, String) -> Unit) {
        try {
            val conn = usbManager.openDevice(port.device)
                ?: return onResult(false, "Không mở được kết nối USB")
            port.open(conn)
            port.setParameters(115200, 8, UsbSerialPort.STOPBITS_1, UsbSerialPort.PARITY_NONE)
            serialPort = port
            onResult(true, "Đã kết nối USB OTG (${port.device.deviceName})")
        } catch (e: IOException) {
            onResult(false, "Lỗi mở cổng OTG: ${e.message}")
        }
    }

    fun exchange(packet: ByteArray, readTimeoutMs: Int = 350): ByteArray {
        val port = serialPort ?: throw IOException("Chưa kết nối USB OTG")
        port.write(packet, 300)
        val buf = ByteArray(512)
        val n = port.read(buf, readTimeoutMs)
        return if (n > 0) buf.copyOf(n) else byteArrayOf()
    }

    fun readOriginalFromChip(profile: BoardProfile): Map<Int, ByteArray> {
        val frames = linkedMapOf<Int, ByteArray>()
        for (ctrl in profile.backupCtrls) {
            val raw = exchange(MvsiliconProtocol.cmdQuery(ctrl))
            val fr = MvsiliconProtocol.extractValidFrame(raw, ctrl)
            if (fr != null) frames[ctrl] = fr
        }
        return frames
    }

    fun writeRam(packets: List<ByteArray>) {
        for (pkt in packets) {
            exchange(pkt, 200)
        }
    }

    fun saveFlash(): ByteArray = exchange(MvsiliconProtocol.cmdSaveFlash(), 500)

    fun close() {
        try { serialPort?.close() } catch (_: Exception) {}
        serialPort = null
    }
}
