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
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import android.graphics.drawable.GradientDrawable
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat

class MainActivity : ComponentActivity() {
    private data class VideoPreset(val width: Int, val height: Int, val fps: Int, val jpegQuality: Int, val label: String)
    private val videoPresets = listOf(
        VideoPreset(854, 480, 24, 76, "480p · 24 FPS · Cân bằng"),
        VideoPreset(640, 360, 24, 72, "360p · 24 FPS · Mượt"),
        VideoPreset(960, 540, 24, 80, "540p · 24 FPS"),
        VideoPreset(1280, 720, 24, 82, "720p · 24 FPS · Nét"),
        VideoPreset(1280, 720, 30, 82, "720p · 30 FPS · Mượt"),
        VideoPreset(1920, 1080, 20, 84, "1080p · 20 FPS · Chất lượng")
    )
    private lateinit var previewView: PreviewView
    private lateinit var statusView: TextView
    private lateinit var addressView: TextView
    private lateinit var pairingCodeView: TextView
    private lateinit var performanceView: TextView
    private lateinit var adaptiveButton: Button
    private lateinit var micButton: Button
    private lateinit var lensButton: Button
    private lateinit var qualityButton: Button
    private lateinit var streamButton: Button
    private lateinit var pairingButton: Button
    private lateinit var updateButton: Button
    private var streamingService: StreamingService? = null
    private var isBound = false
    private var useFrontCamera = false
    private var micEnabled = false
    private var currentPresetIndex = 0
    private var adaptiveQualityEnabled = true
    private val uiHandler = Handler(Looper.getMainLooper())
    private val statsRunnable = object : Runnable {
        override fun run() {
            streamingService?.let { service ->
                performanceView.text = service.performanceSummary()
                updatePairingDisplay(service)
            }
            uiHandler.postDelayed(this, 1000L)
        }
    }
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
        val scroll = ScrollView(this).apply {
            isFillViewport = true
            setBackgroundColor(0xFF10151D.toInt())
            isVerticalScrollBarEnabled = false
        }
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(14), dp(16), dp(18))
            setBackgroundColor(0xFF10151D.toInt())
        }
        scroll.addView(root, android.view.ViewGroup.LayoutParams(-1, -2))
        val heading = TextView(this).apply {
            text = "WiCam"
            textSize = 25f
            setTextColor(0xFFF4F7FA.toInt())
            gravity = Gravity.CENTER_VERTICAL
        }
        root.addView(heading, LinearLayout.LayoutParams(-1, dp(38)))
        val subtitle = TextView(this).apply {
            text = "Webcam Wi-Fi / USB ADB · giữ phát khi thu nhỏ · dùng OBS cho nhiều ứng dụng"
            textSize = 13f
            setTextColor(0xFFABB6C4.toInt())
        }
        root.addView(subtitle, LinearLayout.LayoutParams(-1, dp(34)))

        val section = TextView(this).apply {
            text = "CAMERA STUDIO  /  LIVE CONNECTION"
            textSize = 10f; letterSpacing = 0.12f
            setTextColor(0xFF7E9AB5.toInt())
            setPadding(0, dp(8), 0, dp(4))
        }
        root.addView(section, LinearLayout.LayoutParams(-1, dp(28)))

        previewView = PreviewView(this).apply {
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            scaleType = PreviewView.ScaleType.FILL_CENTER
            background = roundedCard(0xFF070B12.toInt(), dp(18))
            clipToOutline = true
        }
        root.addView(previewView, LinearLayout.LayoutParams(-1, dp(230)).apply {
            topMargin = dp(8); bottomMargin = dp(12)
        })

        statusView = TextView(this).apply {
            text = "Đang khởi tạo..."
            textSize = 14f
            setTextColor(0xFF70D6B5.toInt())
        }
        root.addView(statusView, LinearLayout.LayoutParams(-1, dp(28)))

        val pairingCard = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(12), dp(8), dp(12), dp(8))
            background = roundedCard(0xFF172536.toInt(), dp(18))
            elevation = dp(2).toFloat()
        }
        TextView(this).apply {
            text = "GHÉP ĐÔI AN TOÀN · NHẬP PIN NÀY TRÊN WINDOWS"
            textSize = 10f
            setTextColor(0xFF9FB1C5.toInt())
        }.also { pairingCard.addView(it) }
        pairingCodeView = TextView(this).apply {
            text = "------"
            textSize = 30f
            letterSpacing = 0.24f
            gravity = Gravity.CENTER
            setTextColor(0xFF79E0C0.toInt())
            typeface = android.graphics.Typeface.MONOSPACE
            setPadding(0, dp(2), 0, dp(2))
        }
        pairingCard.addView(pairingCodeView, LinearLayout.LayoutParams(-1, dp(48)))
        TextView(this).apply {
            text = "Trên WiCam PC, chọn USB ADB hoặc Wi-Fi, nhập 6 số này rồi nhấn Ghép đôi. PIN chỉ dùng một lần."
            textSize = 10f
            setTextColor(0xFF9FB1C5.toInt())
            gravity = Gravity.CENTER
        }.also { pairingCard.addView(it, LinearLayout.LayoutParams(-1, dp(34))) }
        addressView = TextView(this).apply {
            text = "Đang kiểm tra địa chỉ mạng..."
            textSize = 11f
            gravity = Gravity.CENTER
            setTextColor(0xFFBAC7D5.toInt())
        }
        pairingCard.addView(addressView, LinearLayout.LayoutParams(-1, dp(20)))
        val pairingActions = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val copyPinButton = makeButton("Sao chép PIN", 0xFF34445A.toInt()) { copyPairingCode() }
        pairingButton = makeButton("Tạo PIN mới", 0xFF34445A.toInt()) {
            val code = streamingService?.renewPairingCode()
            if (code != null) {
                updateUiFromService()
                Toast.makeText(this, "Đã tạo PIN mới.", Toast.LENGTH_SHORT).show()
            } else Toast.makeText(this, "Dịch vụ chưa sẵn sàng.", Toast.LENGTH_SHORT).show()
        }
        pairingActions.addView(copyPinButton, LinearLayout.LayoutParams(0, dp(38), 1f).apply { rightMargin = dp(4) })
        pairingActions.addView(pairingButton, LinearLayout.LayoutParams(0, dp(38), 1f).apply { leftMargin = dp(4) })
        pairingCard.addView(pairingActions)
        root.addView(pairingCard, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(4); bottomMargin = dp(8) })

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
        root.addView(qualityButton, LinearLayout.LayoutParams(-1, dp(42)).apply { topMargin = dp(5) })
        adaptiveButton = makeButton("Tự tối ưu chất lượng: BẬT", 0xFF277C68.toInt()) {
            adaptiveQualityEnabled = !adaptiveQualityEnabled
            streamingService?.setAdaptiveQualityEnabled(adaptiveQualityEnabled)
            adaptiveButton.text = if (adaptiveQualityEnabled) "Tự tối ưu chất lượng: BẬT" else "Tự tối ưu chất lượng: TẮT"
            statusView.text = if (adaptiveQualityEnabled) "WiCam sẽ tự giảm/tăng JPEG khi máy quá tải." else "Đang giữ chất lượng JPEG đã chọn."
        }
        root.addView(adaptiveButton, LinearLayout.LayoutParams(-1, dp(38)).apply { topMargin = dp(5) })
        performanceView = TextView(this).apply {
            text = "Nguồn -- FPS · encode -- ms · JPEG --%"
            textSize = 10f
            setTextColor(0xFF9FB1C5.toInt())
            gravity = Gravity.CENTER
        }
        root.addView(performanceView, LinearLayout.LayoutParams(-1, dp(30)))

        updateButton = makeButton("Kiểm tra bản cập nhật", 0xFF243B52.toInt()) {
            try {
                val intent = Intent(Intent.ACTION_VIEW, android.net.Uri.parse("https://github.com/Hero-Entertainment114/WiCam/releases/latest"))
                startActivity(intent)
            } catch (_: Exception) {
                Toast.makeText(this, "Không thể mở trang cập nhật.", Toast.LENGTH_SHORT).show()
            }
        }
        root.addView(updateButton, LinearLayout.LayoutParams(-1, dp(42)).apply { topMargin = dp(8) })
        setContentView(scroll)
    }

    private fun makeButton(label: String, color: Int, action: () -> Unit): Button = Button(this).apply {
        text = label; textSize = 10f; isAllCaps = false
        setTextColor(0xFFFFFFFF.toInt())
        backgroundTintList = android.content.res.ColorStateList.valueOf(color)
        setOnClickListener { action() }
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private fun roundedCard(color: Int, radius: Int): GradientDrawable = GradientDrawable().apply {
        setColor(color)
        cornerRadius = radius.toFloat()
        setStroke(dp(1), 0xFF293B50.toInt())
    }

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
                "Microphone đang truyền qua Wi-Fi hoặc USB ADB."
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
            statusView.text = "Đang bật camera và máy chủ Wi-Fi / USB..."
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
            statusView.text = if (micEnabled) "Microphone đang truyền qua Wi-Fi hoặc USB ADB." else "Đã tắt truyền microphone."
        } else Toast.makeText(this, "Không bật được microphone. Kiểm tra quyền và thiết bị.", Toast.LENGTH_LONG).show()
    }

    private fun copyPairingCode() {
        val code = streamingService?.currentPairingCode.orEmpty()
        if (code.length != 6) {
            Toast.makeText(this, "PIN chưa sẵn sàng.", Toast.LENGTH_SHORT).show()
            return
        }
        val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        clipboard.setPrimaryClip(ClipData.newPlainText("WiCam pairing PIN", code))
        Toast.makeText(this, "Đã sao chép PIN ghép đôi.", Toast.LENGTH_SHORT).show()
    }

    private fun updatePairingDisplay(service: StreamingService) {
        val remaining = service.pairingCodeRemainingSeconds
        pairingCodeView.text = service.currentPairingCode.chunked(3).joinToString(" ")
        addressView.text = buildString {
            append(if (service.localAddress.isNotBlank()) "IP Wi-Fi: ${service.localAddress}" else "Không có Wi-Fi IP · USB ADB vẫn có thể kết nối qua cáp")
            append(" · PIN hết hạn sau ${remaining / 60}:${String.format(java.util.Locale.US, "%02d", remaining % 60)}")
            if (service.pairingJustSucceeded) append(" · ĐÃ GHÉP ĐÔI THÀNH CÔNG")
        }
    }

    private fun copyUrl() {
        val url = streamingService?.obsBrowserUrl.orEmpty()
        if (url.startsWith("http://")) {
            val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            clipboard.setPrimaryClip(ClipData.newPlainText("WiCam OBS Browser Source", url))
            Toast.makeText(this, "Đã sao chép URL OBS Browser Source", Toast.LENGTH_SHORT).show()
        } else Toast.makeText(
            this,
            "Chưa có URL Wi-Fi. Với USB ADB, ghép đôi trên WiCam Windows rồi sao chép URL OBS từ máy tính.",
            Toast.LENGTH_LONG
        ).show()
    }

    private fun updateUiFromService() {
        val service = streamingService ?: return
        val url = service.videoUrl
        updatePairingDisplay(service)
        performanceView.text = service.performanceSummary()
        adaptiveButton.text = if (adaptiveQualityEnabled) "Tự tối ưu chất lượng: BẬT" else "Tự tối ưu chất lượng: TẮT"
        service.setAdaptiveQualityEnabled(adaptiveQualityEnabled)
        micEnabled = service.isMicEnabled
        micButton.text = if (micEnabled) "Tắt microphone" else "Bật microphone"
        qualityButton.text = "Chất lượng: ${videoPresets[currentPresetIndex].label}"
        streamButton.text = if (service.isStreaming) "Dừng phát" else "Bắt đầu phát"
        statusView.text = when {
            service.isStreaming && url.isNotBlank() -> "Máy chủ đang phát · có thể kết nối qua Wi-Fi hoặc USB ADB."
            service.isStreaming -> "Máy chủ đang phát · USB ADB vẫn dùng được dù không có Wi-Fi."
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
        uiHandler.removeCallbacks(statsRunnable)
        uiHandler.post(statsRunnable)
        if (::previewView.isInitialized) {
            streamingService?.let { service ->
                service.setTargetRotation(previewView.display?.rotation ?: Surface.ROTATION_0)
                updateUiFromService()
            }
        }
    }

    override fun onStop() {
        uiHandler.removeCallbacks(statsRunnable)
        streamingService?.setPreviewSurfaceProvider(null)
        if (isBound) {
            unbindService(connection)
            isBound = false
        }
        streamingService = null
        super.onStop()
    }
}
