package com.anx.mvsilicondsp

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.usb.UsbConstants
import android.hardware.usb.UsbDevice
import android.hardware.usb.UsbDeviceConnection
import android.hardware.usb.UsbEndpoint
import android.hardware.usb.UsbInterface
import android.hardware.usb.UsbManager
import android.os.Build
import com.hoho.android.usbserial.driver.UsbSerialPort
import com.hoho.android.usbserial.driver.UsbSerialProber
import java.io.IOException

class OtgMvsiliconManager(private val context: Context) {
    companion object {
        const val ACTION_USB_PERMISSION = "com.anx.mvsilicondsp.USB_PERMISSION"
        private val MVSILICON_VIDS = setOf(0x8888, 0x10D6, 0x0483)
    }

    private val usbManager = context.getSystemService(Context.USB_SERVICE) as UsbManager
    private var serialPort: UsbSerialPort? = null
    private var hidConn: UsbDeviceConnection? = null
    private var hidIntf: UsbInterface? = null
    private var hidEpOut: UsbEndpoint? = null
    private var hidEpIn: UsbEndpoint? = null
    private var hidReportSize: Int = 256
    private var hidUseGetReport: Boolean = false

    val isConnected: Boolean
        get() = serialPort != null || hidConn != null

    fun detectAndConnect(onResult: (Boolean, String) -> Unit) {
        val drivers = UsbSerialProber.getDefaultProber().findAllDrivers(usbManager)
        if (drivers.isNotEmpty()) {
            val driver = drivers[0]
            val device = driver.device
            ensurePermission(device) { granted ->
                if (granted) openSerialPort(driver.ports[0], onResult)
                else onResult(false, "Người dùng từ chối quyền USB OTG")
            }
            return
        }

        val hidCandidate = findMvsiliconHidDevice()
        if (hidCandidate != null) {
            val (device, intf) = hidCandidate
            ensurePermission(device) { granted ->
                if (granted) openHidInterface(device, intf, onResult)
                else onResult(false, "Người dùng từ chối quyền USB HID OTG")
            }
            return
        }

        onResult(false, "Chưa phát hiện thiết bị USB OTG (Serial hoặc HID MVSilicon)")
    }

    private fun findMvsiliconHidDevice(): Pair<UsbDevice, UsbInterface>? {
        val devices = usbManager.deviceList.values
        val sorted = devices.sortedByDescending { if (it.vendorId in MVSILICON_VIDS) 1 else 0 }
        for (dev in sorted) {
            var fallback: UsbInterface? = null
            for (i in 0 until dev.interfaceCount) {
                val intf = dev.getInterface(i)
                if (intf.interfaceClass != UsbConstants.USB_CLASS_HID) continue
                var hasOut = false
                var hasIn = false
                for (e in 0 until intf.endpointCount) {
                    val ep = intf.getEndpoint(e)
                    if (ep.direction == UsbConstants.USB_DIR_OUT) hasOut = true
                    if (ep.direction == UsbConstants.USB_DIR_IN) hasIn = true
                }
                if (hasOut && hasIn) return dev to intf
                if (fallback == null && (hasIn || dev.vendorId in MVSILICON_VIDS)) {
                    fallback = intf
                }
            }
            if (fallback != null && dev.vendorId in MVSILICON_VIDS) {
                return dev to fallback
            }
        }
        return null
    }

    private fun ensurePermission(device: UsbDevice, callback: (Boolean) -> Unit) {
        if (usbManager.hasPermission(device)) {
            callback(true)
            return
        }
        val flags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) PendingIntent.FLAG_MUTABLE else 0
        val pi = PendingIntent.getBroadcast(context, 0, Intent(ACTION_USB_PERMISSION), flags)
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(ctx: Context?, intent: Intent?) {
                if (intent?.action == ACTION_USB_PERMISSION) {
                    try { context.unregisterReceiver(this) } catch (_: Exception) {}
                    val granted = intent.getBooleanExtra(UsbManager.EXTRA_PERMISSION_GRANTED, false)
                    callback(granted)
                }
            }
        }
        context.registerReceiver(receiver, IntentFilter(ACTION_USB_PERMISSION))
        usbManager.requestPermission(device, pi)
    }

    private fun openSerialPort(port: UsbSerialPort, onResult: (Boolean, String) -> Unit) {
        try {
            close()
            val conn = usbManager.openDevice(port.device)
                ?: return onResult(false, "Không mở được kết nối USB Serial")
            port.open(conn)
            port.setParameters(115200, 8, UsbSerialPort.STOPBITS_1, UsbSerialPort.PARITY_NONE)
            serialPort = port
            onResult(true, "Đã kết nối USB Serial OTG (${port.device.productName ?: port.device.deviceName})")
        } catch (e: IOException) {
            onResult(false, "Lỗi mở cổng Serial OTG: ${e.message}")
        }
    }

    private fun openHidInterface(device: UsbDevice, intf: UsbInterface, onResult: (Boolean, String) -> Unit) {
        try {
            close()
            val conn = usbManager.openDevice(device)
                ?: return onResult(false, "Không mở được kết nối USB HID")
            if (!conn.claimInterface(intf, true)) {
                conn.close()
                return onResult(false, "Không chiếm được giao diện HID (Interface ${intf.id})")
            }
            var epOut: UsbEndpoint? = null
            var epIn: UsbEndpoint? = null
            var rptSize = 256
            for (e in 0 until intf.endpointCount) {
                val ep = intf.getEndpoint(e)
                if (ep.direction == UsbConstants.USB_DIR_OUT) {
                    epOut = ep
                    if (ep.maxPacketSize in listOf(64, 128, 256, 512)) rptSize = ep.maxPacketSize
                } else if (ep.direction == UsbConstants.USB_DIR_IN) {
                    epIn = ep
                    if (ep.maxPacketSize in listOf(64, 128, 256, 512)) rptSize = ep.maxPacketSize
                }
            }
            hidConn = conn
            hidIntf = intf
            hidEpOut = epOut
            hidEpIn = epIn
            hidReportSize = maxOf(256, rptSize)
            hidUseGetReport = false
            val name = device.productName ?: String.format("VID_%04X&PID_%04X", device.vendorId, device.productId)
            onResult(true, "Đã kết nối USB HID OTG ($name | IF ${intf.id})")
        } catch (e: Exception) {
            onResult(false, "Lỗi mở cổng HID OTG: ${e.message}")
        }
    }

    fun exchange(packet: ByteArray, readTimeoutMs: Int = 350): ByteArray {
        val port = serialPort
        if (port != null) {
            port.write(packet, 300)
            val buf = ByteArray(512)
            val n = port.read(buf, readTimeoutMs)
            return if (n > 0) buf.copyOf(n) else byteArrayOf()
        }

        val conn = hidConn ?: throw IOException("Chưa kết nối USB OTG")
        val intf = hidIntf ?: throw IOException("Chưa có USB HID Interface")
        val reportSize = hidReportSize

        var offset = 0
        while (offset < packet.size) {
            val chunk = ByteArray(reportSize)
            val len = minOf(reportSize, packet.size - offset)
            System.arraycopy(packet, offset, chunk, 0, len)
            val epOut = hidEpOut
            val sent = if (epOut != null) {
                conn.bulkTransfer(epOut, chunk, reportSize, 300)
            } else {
                // HID Class SET_REPORT (Output, Report ID 0)
                conn.controlTransfer(0x21, 0x09, 0x0200, intf.id, chunk, reportSize, 300)
            }
            if (sent < 0) {
                throw IOException("Lỗi gửi USB HID (code=$sent)")
            }
            offset += len
        }

        Thread.sleep(20)
        val rx = ByteArray(reportSize)
        if (!hidUseGetReport && hidEpIn != null) {
            val n = conn.bulkTransfer(hidEpIn, rx, reportSize, minOf(60, readTimeoutMs))
            if (n > 0) return rx.copyOf(n)
        }
        // Fallback: HID Class GET_REPORT (Input, Report ID 0) dùng trên BPxx SDK V0.3.2
        val nCtrl = conn.controlTransfer(0xA1, 0x01, 0x0100, intf.id, rx, reportSize, readTimeoutMs)
        if (nCtrl > 0) {
            hidUseGetReport = true
            return rx.copyOf(nCtrl)
        }
        return byteArrayOf()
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
        try {
            val c = hidConn
            val i = hidIntf
            if (c != null && i != null) c.releaseInterface(i)
            c?.close()
        } catch (_: Exception) {}
        hidConn = null
        hidIntf = null
        hidEpOut = null
        hidEpIn = null
        hidUseGetReport = false
    }
}
