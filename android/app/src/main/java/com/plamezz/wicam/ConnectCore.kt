package com.plamezz.wicam

import android.util.Base64
import org.json.JSONObject
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap

private const val CONNECT_QR_PREFIX = "WICAM-CONNECT-V1:"
private const val CONNECT_INVITE_TTL_SECONDS = 120L

/** A short-lived invitation envelope. It is deliberately not a session credential. */
data class ConnectInvite(
    val ticket: String,
    val deviceId: String,
    val host: String,
    val port: Int,
    val tlsFingerprint: String,
    val desktopId: String,
    val desktopName: String,
    val createdAt: Long,
    val expiresAt: Long
)

/** Strict parser for the cross-platform QR contract in protocol/WICAM_CONNECT_CORE_V1.md. */
object ConnectCore {
    fun parseInvite(
        raw: String,
        expectedFingerprint: String,
        localIpv4Addresses: Set<String>,
        nowSeconds: Long = System.currentTimeMillis() / 1000L
    ): ConnectInvite {
        require(raw.startsWith(CONNECT_QR_PREFIX)) { "Đây không phải mã WiCam Connect." }
        val encoded = raw.removePrefix(CONNECT_QR_PREFIX)
        require(encoded.isNotBlank() && encoded.length <= 4096 && encoded.matches(Regex("[A-Za-z0-9_-]+"))) {
            "Dữ liệu QR không hợp lệ."
        }
        val jsonBytes = Base64.decode(encoded, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING)
        val root = JSONObject(String(jsonBytes, Charsets.UTF_8))
        require(root.optString("schema") == "wicam.connect.invite" && root.optInt("version", -1) == 1) {
            "Phiên bản lời mời WiCam không được hỗ trợ."
        }
        require(root.optString("transport") == "wifi") { "QR hiện chỉ hỗ trợ kết nối Wi-Fi nội mạng." }
        val endpoint = root.optJSONObject("endpoint") ?: throw IllegalArgumentException("Lời mời thiếu endpoint.")
        val desktop = root.optJSONObject("desktop") ?: throw IllegalArgumentException("Lời mời thiếu thông tin máy tính.")
        require(endpoint.optString("scheme") == "https") { "WiCam Connect yêu cầu HTTPS." }
        val host = endpoint.optString("host")
        val port = endpoint.optInt("port", -1)
        require(host in localIpv4Addresses) { "Mã QR không thuộc địa chỉ WiCam trên điện thoại này hoặc không cùng mạng." }
        require(port == 8765) { "Cổng WiCam trong mã QR không hợp lệ." }
        val fingerprint = root.optString("tls_fingerprint").lowercase()
        val deviceId = root.optString("device_id").lowercase()
        require(fingerprint.matches(Regex("[0-9a-f]{64}")) && fingerprint == expectedFingerprint.lowercase()) {
            "Mã QR không khớp danh tính TLS của điện thoại này. Hãy quét mã mới từ WiCam PC."
        }
        require(deviceId == fingerprint) { "Danh tính thiết bị không khớp dấu vân tay TLS." }
        val ticket = root.optString("ticket")
        require(ticket.matches(Regex("[0-9a-f]{32}"))) { "Mã vé QR không hợp lệ." }
        val desktopId = desktop.optString("id")
        require(runCatching { UUID.fromString(desktopId).toString() == desktopId }.getOrDefault(false)) {
            "Danh tính máy tính không hợp lệ."
        }
        val desktopName = desktop.optString("name").trim()
        require(desktopName.isNotEmpty() && desktopName.length <= 64 && desktopName.none { it.code < 32 }) {
            "Tên máy tính không hợp lệ."
        }
        val createdAt = root.optLong("created_at", -1L)
        val expiresAt = root.optLong("expires_at", -1L)
        require(createdAt > 0L && expiresAt > createdAt && expiresAt - createdAt <= CONNECT_INVITE_TTL_SECONDS) {
            "Thời hạn lời mời không hợp lệ."
        }
        require(createdAt <= nowSeconds + 30L && expiresAt > nowSeconds) {
            "Mã QR đã hết hạn. Hãy tạo mã mới trên WiCam PC."
        }
        return ConnectInvite(ticket, deviceId, host, port, fingerprint, desktopId, desktopName, createdAt, expiresAt)
    }
}

/** Memory-only one-use approvals; server restart automatically invalidates all pending tickets. */
class ConnectSessionManager {
    private val approvals = ConcurrentHashMap<String, ConnectInvite>()

    fun approve(invite: ConnectInvite, nowSeconds: Long = System.currentTimeMillis() / 1000L): Boolean {
        if (invite.expiresAt <= nowSeconds) return false
        purge(nowSeconds)
        if (approvals.size >= 16) return false
        return approvals.putIfAbsent(invite.ticket, invite) == null
    }

    fun isApproved(ticket: String, nowSeconds: Long = System.currentTimeMillis() / 1000L): Boolean {
        if (!ticket.matches(Regex("[0-9a-f]{32}"))) return false
        val invite = approvals[ticket] ?: return false
        if (invite.expiresAt <= nowSeconds) {
            approvals.remove(ticket, invite)
            return false
        }
        return true
    }

    fun consume(ticket: String, nowSeconds: Long = System.currentTimeMillis() / 1000L): ConnectInvite? {
        if (!ticket.matches(Regex("[0-9a-f]{32}"))) return null
        val invite = approvals.remove(ticket) ?: return null
        return invite.takeIf { it.expiresAt > nowSeconds }
    }

    fun clear() = approvals.clear()

    private fun purge(nowSeconds: Long) {
        approvals.entries.removeIf { it.value.expiresAt <= nowSeconds }
    }
}
