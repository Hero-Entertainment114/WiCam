package com.plamezz.wicam

import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.Bundle
import android.os.IBinder
import android.view.Gravity
import android.view.Surface
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat

class MainActivity : ComponentActivity() {
    private data class VideoPreset(val width: Int, val height: Int, val fps: Int, val jpegQuality: Int, val label: String)
    private val videoPresets = listOf(
        VideoPreset(640, 360, 20, 68, "360p · 20 FPS · Mượt nhất"),
        VideoPreset(854, 480, 15, 68, "480p · 15 FPS"),
        VideoPreset(960, 540, 15, 70, "540p · 15 FPS"),
        VideoPreset(1280, 720, 15, 74, "720p · 15 FPS")
    )
    private lateinit var previewView: PreviewView
    private lateinit var statusView: TextView
    private lateinit var addressView: TextView
    private lateinit var micButton: Button
    private lateinit var lensButton: Button
    private lateinit var qualityButton: Button
    private lateinit var streamButton: Button
    private lateinit var pairingButton: Button
    private var streamingService: StreamingService? = null
    private var isBound = false
    private var useFrontCamera = false
    private var micEnabled = false
    private var currentPresetIndex = 0
    private val uiHandler = Handler(Looper.getMainLooper())
    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { result ->
        handlePermissionResult(result)
    }
    private var enableMicAfterPermission = false
    private var micEnableRetryScheduled = false
    private var micEnableRetryCount = 0

    private val connection = object : ServiceConnection {
        override fun onServiceConnected(name: ComponentName?, binder: IBinder?) {
            val local = binder as? StreamingService.LocalBinder ?: return
            streamingService = local.service()
            isBound = true
            streamingService?.setPreviewSurfaceProvider(previewView.surfaceProvider)
            streamingService?.setTargetRotation(previewView.display?.rotation ?: Surface.ROTATION_0)
            applyVideoPreset()
            micEnabled = streamingService?.isMicEnabled == true
            updateUiFromService()
            applyPendingMicrophoneEnable()
        }
        override fun onServiceDisconnected(name: ComponentName?) {
            streamingService = null
            isBound = false
            statusView.text = "Mất kết nối với dịch vụ camera."
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        currentPresetIndex = getPreferences(MODE_PRIVATE).getInt("quality_index_v2", 0).coerceIn(videoPresets.indices)
        buildUi()
        ensurePermissionsAndStart()
    }

    private fun buildUi() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(14), dp(16), dp(12))
            setBackgroundColor(0xFF10151D.toInt())
        }
        val heading = TextView(this).apply {
            text = "WiCam"
            textSize = 25f
            setTextColor(0xFFF4F7FA.toInt())
            gravity = Gravity.CENTER_VERTICAL
        }
        root.addView(heading, LinearLayout.LayoutParams(-1, dp(38)))
        val subtitle = TextView(this).apply {
            text = "Webcam Wi-Fi · giữ phát khi thu nhỏ · dùng OBS để chia sẻ nhiều ứng dụng"
            textSize = 13f
            setTextColor(0xFFABB6C4.toInt())
        }
        root.addView(subtitle, LinearLayout.LayoutParams(-1, dp(28)))

        previewView = PreviewView(this).apply {
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            scaleType = PreviewView.ScaleType.FILL_CENTER
            setBackgroundColor(0xFF05070A.toInt())
        }
        root.addView(previewView, LinearLayout.LayoutParams(-1, 0, 1f).apply {
            topMargin = dp(8); bottomMargin = dp(12)
        })

        statusView = TextView(this).apply {
            text = "Đang khởi tạo..."
            textSize = 14f
            setTextColor(0xFF70D6B5.toInt())
        }
        root.addView(statusView, LinearLayout.LayoutParams(-1, dp(28)))

        addressView = TextView(this).apply {
            text = "Địa chỉ Wi-Fi đang được tạo..."
            textSize = 12f
            setTextColor(0xFFE1E8EF.toInt())
            setTextIsSelectable(true)
            setPadding(dp(10), dp(9), dp(10), dp(9))
            setBackgroundColor(0xFF202A37.toInt())
        }
        root.addView(addressView, LinearLayout.LayoutParams(-1, -2).apply {
            topMargin = dp(4); bottomMargin = dp(10)
        })

        val buttons = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER }
        streamButton = makeButton("Dừng phát", 0xFF8B3E48.toInt()) { toggleStreaming() }
        lensButton = makeButton("Đổi camera", 0xFF34445A.toInt()) {
            streamingService?.switchCamera()
            useFrontCamera = !useFrontCamera
            lensButton.text = if (useFrontCamera) "Camera trước" else "Camera sau"
        }
        micButton = makeButton("Tắt microphone", 0xFF277C68.toInt()) { toggleMicrophone() }
        val copyButton = makeButton("URL cho OBS", 0xFF34445A.toInt()) { copyUrl() }
        buttons.addView(streamButton, LinearLayout.LayoutParams(0, dp(46), 1f).apply { rightMargin = dp(4) })
        buttons.addView(lensButton, LinearLayout.LayoutParams(0, dp(46), 1f).apply { leftMargin = dp(4); rightMargin = dp(4) })
        buttons.addView(micButton, LinearLayout.LayoutParams(0, dp(46), 1f).apply { leftMargin = dp(4); rightMargin = dp(4) })
        buttons.addView(copyButton, LinearLayout.LayoutParams(0, dp(46), 1f).apply { leftMargin = dp(4) })
        root.addView(buttons, LinearLayout.LayoutParams(-1, dp(46)))
        qualityButton = makeButton("Chất lượng: ${videoPresets[currentPresetIndex].label}", 0xFF277C68.toInt()) {
            currentPresetIndex = (currentPresetIndex + 1) % videoPresets.size
            getPreferences(MODE_PRIVATE).edit().putInt("quality_index_v2", currentPresetIndex).apply()
            applyVideoPreset()
            qualityButton.text = "Chất lượng: ${videoPresets[currentPresetIndex].label}"
            statusView.text = "Đã đổi chất lượng phát từ điện thoại."
        }
        root.addView(qualityButton, LinearLayout.LayoutParams(-1, dp(42)).apply { topMargin = dp(7) })
        pairingButton = makeButton("Tạo mã ghép đôi mới", 0xFF34445A.toInt()) {
            val code = streamingService?.renewPairingCode()
            if (code != null) {
                updateUiFromService()
                Toast.makeText(this, "Mã ghép đôi mới: $code", Toast.LENGTH_LONG).show()
            } else Toast.makeText(this, "Dịch vụ chưa sẵn sàng.", Toast.LENGTH_SHORT).show()
        }
        root.addView(pairingButton, LinearLayout.LayoutParams(-1, dp(42)).apply { topMargin = dp(7) })
        setContentView(root)
    }

    private fun makeButton(label: String, color: Int, action: () -> Unit): Button = Button(this).apply {
        text = label; textSize = 10f; isAllCaps = false
        setTextColor(0xFFFFFFFF.toInt())
        backgroundTintList = android.content.res.ColorStateList.valueOf(color)
        setOnClickListener { action() }
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private fun ensurePermissionsAndStart() {
        val required = mutableListOf(Manifest.permission.CAMERA, Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= 33) required.add(Manifest.permission.POST_NOTIFICATIONS)
        val missing = required.filter {
            ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED
        }
        if (missing.isNotEmpty()) {
            permissionLauncher.launch(missing.toTypedArray())
        } else {
            startStreamingService()
        }
    }

    private fun handlePermissionResult(result: Map<String, Boolean>) {
        if (!hasCameraPermission()) {
            enableMicAfterPermission = false
            statusView.text = "Cần quyền Camera để khởi động WiCam."
            return
        }

        if (result[Manifest.permission.RECORD_AUDIO] == true && hasMicrophonePermission()) {
            enableMicAfterPermission = true
            micEnableRetryCount = 0
        }

        // Microphone and notification permissions are optional: camera streaming
        // must still start when either of those permissions is denied.
        if (streamingService?.isStreaming == true) {
            applyPendingMicrophoneEnable()
        } else {
            startStreamingService()
        }

        if (!hasMicrophonePermission()) {
            Toast.makeText(
                this,
                "Chưa cấp quyền microphone. Hình ảnh vẫn hoạt động bình thường.",
                Toast.LENGTH_LONG
            ).show()
        }
    }

    private fun hasCameraPermission(): Boolean =
        ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED

    private fun applyPendingMicrophoneEnable() {
        if (!enableMicAfterPermission) return
        if (!hasMicrophonePermission()) {
            enableMicAfterPermission = false
            micEnableRetryCount = 0
            return
        }

        val service = streamingService ?: return
        if (!service.isStreaming) {
            // CameraX/HTTP startup is asynchronous. Retry briefly rather than
            // silently losing the user's microphone-enable action.
            if (micEnableRetryCount >= 20) {
                enableMicAfterPermission = false
                micEnableRetryCount = 0
                Toast.makeText(this, "Dịch vụ camera chưa sẵn sàng. Hãy thử bật microphone lại.", Toast.LENGTH_LONG).show()
                return
            }
            if (!micEnableRetryScheduled) {
                micEnableRetryScheduled = true
                micEnableRetryCount++
                uiHandler.postDelayed({
                    micEnableRetryScheduled = false
                    applyPendingMicrophoneEnable()
                }, 250L)
            }
            return
        }

        enableMicAfterPermission = false
        micEnableRetryCount = 0
        if (service.setMicEnabled(true)) {
            micEnabled = service.isMicEnabled
            micButton.text = if (micEnabled) "Tắt microphone" else "Bật microphone"
            statusView.text = if (micEnabled) {
                "Microphone đang truyền qua Wi-Fi."
            } else {
                "Không thể bật microphone."
            }
        } else {
            micEnabled = false
            micButton.text = "Bật microphone"
            Toast.makeText(this, "Không bật được microphone. Kiểm tra quyền và thiết bị.", Toast.LENGTH_LONG).show()
        }
    }

    private fun startStreamingService() {
        val intent = Intent(this, StreamingService::class.java)
            .setAction(StreamingService.ACTION_START)
            .putExtra(StreamingService.EXTRA_FRONT_CAMERA, useFrontCamera)
        try {
            ContextCompat.startForegroundService(this, intent)
            if (!isBound) isBound = bindService(intent, connection, Context.BIND_AUTO_CREATE)
            statusView.text = "Đang bật camera và máy chủ Wi-Fi..."
            streamButton.text = "Đang khởi động..."
            uiHandler.postDelayed({
                if (!isFinishing) {
                    applyPendingMicrophoneEnable()
                    updateUiFromService()
                }
            }, 400L)
        } catch (error: Exception) {
            statusView.text = "Không thể khởi động: ${error.localizedMessage}"
        }
    }

    private fun toggleStreaming() {
        val service = streamingService
        if (service?.isStreaming == true) {
            service.stopStreamingNow()
            micEnabled = false
            micButton.text = "Bật microphone"
            streamButton.text = "Bắt đầu phát"
            statusView.text = "Đã dừng phát. Nhấn Bắt đầu phát để mở lại camera."
        } else {
            startStreamingService()
        }
    }

    private fun applyVideoPreset() {
        val preset = videoPresets[currentPresetIndex]
        streamingService?.setVideoQuality(preset.width, preset.height, preset.fps, preset.jpegQuality)
    }

    private fun hasMicrophonePermission(): Boolean =
        ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    private fun toggleMicrophone() {
        val service = streamingService
        if (service == null) {
            Toast.makeText(this, "Dịch vụ camera chưa sẵn sàng.", Toast.LENGTH_SHORT).show()
            return
        }
        val currentlyEnabled = service.isMicEnabled
        if (!currentlyEnabled && !hasMicrophonePermission()) {
            enableMicAfterPermission = true
            micEnableRetryCount = 0
            permissionLauncher.launch(arrayOf(Manifest.permission.RECORD_AUDIO))
            return
        }
        val next = !currentlyEnabled
        if (service.setMicEnabled(next)) {
            micEnabled = next
            micButton.text = if (micEnabled) "Tắt microphone" else "Bật microphone"
            statusView.text = if (micEnabled) "Microphone đang truyền qua Wi-Fi." else "Đã tắt truyền microphone."
        } else Toast.makeText(this, "Không bật được microphone. Kiểm tra quyền và thiết bị.", Toast.LENGTH_LONG).show()
    }

    private fun copyUrl() {
        val url = streamingService?.obsBrowserUrl.orEmpty()
        if (url.startsWith("http://")) {
            val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            clipboard.setPrimaryClip(ClipData.newPlainText("WiCam OBS Browser Source", url))
            Toast.makeText(this, "Đã sao chép URL OBS Browser Source", Toast.LENGTH_SHORT).show()
        } else Toast.makeText(this, "Chưa có địa chỉ Wi-Fi. Hãy kiểm tra kết nối mạng.", Toast.LENGTH_SHORT).show()
    }

    private fun updateUiFromService() {
        val service = streamingService ?: return
        val url = service.videoUrl
        addressView.text = "Mã ghép đôi: ${service.currentPairingCode} (dùng một lần, hết hạn sau 10 phút)\n" +
            if (url.isNotBlank()) "OBS Browser Source: ${service.obsBrowserUrl}\nÂm thanh: ${service.audioUrl}" else "Đang chờ địa chỉ Wi-Fi..."
        micEnabled = service.isMicEnabled
        micButton.text = if (micEnabled) "Tắt microphone" else "Bật microphone"
        qualityButton.text = "Chất lượng: ${videoPresets[currentPresetIndex].label}"
        streamButton.text = if (service.isStreaming) "Dừng phát" else "Bắt đầu phát"
        statusView.text = when {
            service.isStreaming && url.isNotBlank() -> "Đang phát qua Wi-Fi. Có thể thu nhỏ ứng dụng."
            service.isStreaming -> "Đang chờ địa chỉ Wi-Fi..."
            else -> "Đang dừng. Nhấn Bắt đầu phát để kết nối lại."
        }
    }

    override fun onStart() {
        super.onStart()
        val intent = Intent(this, StreamingService::class.java)
        if (!isBound && ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            isBound = bindService(intent, connection, Context.BIND_AUTO_CREATE)
        }
    }

    override fun onResume() {
        super.onResume()
        if (::previewView.isInitialized) {
            streamingService?.let { service ->
                service.setTargetRotation(previewView.display?.rotation ?: Surface.ROTATION_0)
                updateUiFromService()
            }
        }
    }

    override fun onStop() {
        streamingService?.setPreviewSurfaceProvider(null)
        if (isBound) {
            unbindService(connection)
            isBound = false
        }
        streamingService = null
        super.onStop()
    }
}
