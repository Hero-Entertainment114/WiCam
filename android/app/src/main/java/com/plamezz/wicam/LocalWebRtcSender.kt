package com.plamezz.wicam

import android.content.Context
import android.util.Log
import androidx.camera.core.ImageProxy
import org.webrtc.DataChannel
import org.webrtc.DefaultVideoDecoderFactory
import org.webrtc.DefaultVideoEncoderFactory
import org.webrtc.EglBase
import org.webrtc.IceCandidate
import org.webrtc.JavaI420Buffer
import org.webrtc.MediaConstraints
import org.webrtc.MediaStream
import org.webrtc.PeerConnection
import org.webrtc.PeerConnectionFactory
import org.webrtc.RtpReceiver
import org.webrtc.SdpObserver
import org.webrtc.SessionDescription
import org.webrtc.VideoFrame
import org.webrtc.VideoSource
import org.webrtc.VideoTrack
import java.nio.ByteBuffer
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

/**
 * Experimental LAN-only WebRTC video sender.
 * CameraX remains the sole owner of the camera; ImageProxy frames are copied into I420 buffers.
 * No STUN/TURN servers are configured in Phase 2, so this is intended for same-LAN testing only.
 */
internal class LocalWebRtcSender(context: Context) : PeerConnection.Observer, AutoCloseable {
    companion object {
        private const val TAG = "WiCamWebRTC"
        private const val SDP_TIMEOUT_SECONDS = 12L
        private const val MAX_WIDTH = 1920
        private const val MAX_HEIGHT = 1080
        @Volatile private var initialized = false

        @Synchronized
        private fun initializeFactory(context: Context) {
            if (initialized) return
            PeerConnectionFactory.initialize(
                PeerConnectionFactory.InitializationOptions.builder(context.applicationContext)
                    .createInitializationOptions()
            )
            initialized = true
        }
    }

    private val eglBase: EglBase
    private val factory: PeerConnectionFactory
    private val videoSource: VideoSource
    private val videoTrack: VideoTrack
    @Volatile private var peer: PeerConnection? = null
    @Volatile private var closed = false
    @Volatile private var connectionReady = false
    val hasPeer: Boolean get() = !closed && peer != null && connectionReady
    @Volatile private var gatheringLatch: CountDownLatch? = null

    init {
        initializeFactory(context)
        eglBase = EglBase.create()
        factory = PeerConnectionFactory.builder()
            .setVideoEncoderFactory(DefaultVideoEncoderFactory(eglBase.eglBaseContext, true, true))
            .setVideoDecoderFactory(DefaultVideoDecoderFactory(eglBase.eglBaseContext))
            .createPeerConnectionFactory()
        videoSource = factory.createVideoSource(false)
        videoSource.capturerObserver.onCapturerStarted(true)
        videoTrack = factory.createVideoTrack("wicam-camera", videoSource)
        videoTrack.setEnabled(true)
    }

    @Synchronized
    fun createAnswer(offerSdp: String): String {
        check(!closed) { "WebRTC sender is closed" }
        require(offerSdp.length in 100..512_000) { "Invalid SDP offer size" }
        check(peer == null) { "A WebRTC peer is already active" }

        val config = PeerConnection.RTCConfiguration(emptyList())
        config.sdpSemantics = PeerConnection.SdpSemantics.UNIFIED_PLAN
        val connection = factory.createPeerConnection(config, this)
            ?: throw IllegalStateException("Could not create WebRTC peer connection")
        peer = connection
        connection.addTrack(videoTrack, listOf("wicam-stream"))

        setDescription(connection, SessionDescription.Type.OFFER, offerSdp, remote = true)

        val answerRef = AtomicReference<SessionDescription?>()
        val createError = AtomicReference<String?>()
        val created = CountDownLatch(1)
        connection.createAnswer(object : SdpObserver {
            override fun onCreateSuccess(description: SessionDescription) {
                answerRef.set(description)
                created.countDown()
            }
            override fun onSetSuccess() = Unit
            override fun onCreateFailure(error: String) { createError.set(error); created.countDown() }
            override fun onSetFailure(error: String) = Unit
        }, MediaConstraints())
        check(created.await(SDP_TIMEOUT_SECONDS, TimeUnit.SECONDS)) { "Timed out creating WebRTC answer" }
        check(createError.get() == null) { "Could not create WebRTC answer: ${createError.get()}" }
        val answer = answerRef.get() ?: throw IllegalStateException("WebRTC returned an empty answer")

        val gathering = CountDownLatch(1)
        gatheringLatch = gathering
        setDescription(connection, answer.type, answer.description, remote = false)
        check(gathering.await(SDP_TIMEOUT_SECONDS, TimeUnit.SECONDS)) { "Timed out gathering LAN ICE candidates" }
        gatheringLatch = null
        return connection.localDescription?.description
            ?: throw IllegalStateException("WebRTC local description is unavailable")
    }

    private fun setDescription(
        connection: PeerConnection,
        type: SessionDescription.Type,
        sdp: String,
        remote: Boolean
    ) {
        val latch = CountDownLatch(1)
        val failure = AtomicReference<String?>()
        val observer = object : SdpObserver {
            override fun onCreateSuccess(description: SessionDescription) = Unit
            override fun onSetSuccess() { latch.countDown() }
            override fun onCreateFailure(error: String) = Unit
            override fun onSetFailure(error: String) { failure.set(error); latch.countDown() }
        }
        val description = SessionDescription(type, sdp)
        if (remote) connection.setRemoteDescription(observer, description)
        else connection.setLocalDescription(observer, description)
        check(latch.await(SDP_TIMEOUT_SECONDS, TimeUnit.SECONDS)) {
            "Timed out setting ${if (remote) "remote" else "local"} WebRTC description"
        }
        check(failure.get() == null) {
            "Could not set ${if (remote) "remote" else "local"} WebRTC description: ${failure.get()}"
        }
    }

    fun sendFrame(image: ImageProxy) {
        if (closed || peer == null) return
        val width = image.width
        val height = image.height
        if (width <= 0 || height <= 0 || width > MAX_WIDTH || height > MAX_HEIGHT || width % 2 != 0 || height % 2 != 0) return
        val planes = image.planes
        if (planes.size < 3) return
        val buffer = try { JavaI420Buffer.allocate(width, height) } catch (error: Exception) {
            Log.w(TAG, "Could not allocate I420 frame", error)
            return
        }
        var frame: VideoFrame? = null
        try {
            copyPlane(planes[0], buffer.dataY, width, height)
            copyPlane(planes[1], buffer.dataU, width / 2, height / 2)
            copyPlane(planes[2], buffer.dataV, width / 2, height / 2)
            frame = VideoFrame(buffer, image.imageInfo.rotationDegrees, image.imageInfo.timestamp)
            videoSource.capturerObserver.onFrameCaptured(frame)
        } catch (error: Exception) {
            Log.w(TAG, "Could not forward CameraX frame to WebRTC", error)
        } finally {
            if (frame != null) frame.release() else buffer.release()
        }
    }

    private fun copyPlane(plane: ImageProxy.PlaneProxy, destination: ByteBuffer, width: Int, height: Int) {
        val source = plane.buffer.duplicate()
        val base = source.position()
        val rowStride = plane.rowStride
        val pixelStride = plane.pixelStride
        if (pixelStride == 1) {
            val rowBytes = ByteArray(width)
            for (row in 0 until height) {
                val sourceRow = base + row * rowStride
                require(sourceRow + width <= source.limit()) { "Camera plane is truncated" }
                source.position(sourceRow)
                source.get(rowBytes, 0, width)
                destination.position(row * width)
                destination.put(rowBytes)
            }
        } else {
            for (row in 0 until height) {
                val sourceRow = base + row * rowStride
                require(sourceRow + (width - 1) * pixelStride < source.limit()) { "Camera plane is truncated" }
                val destinationRow = row * width
                for (column in 0 until width) {
                    destination.put(destinationRow + column, source.get(sourceRow + column * pixelStride))
                }
            }
        }
        destination.position(0)
    }

    override fun onIceGatheringChange(state: PeerConnection.IceGatheringState) {
        if (state == PeerConnection.IceGatheringState.COMPLETE) gatheringLatch?.countDown()
    }
    override fun onSignalingChange(state: PeerConnection.SignalingState) = Unit
    override fun onIceConnectionChange(state: PeerConnection.IceConnectionState) {
        connectionReady = state == PeerConnection.IceConnectionState.CONNECTED ||
            state == PeerConnection.IceConnectionState.COMPLETED
        if (state == PeerConnection.IceConnectionState.FAILED || state == PeerConnection.IceConnectionState.CLOSED) {
            connectionReady = false
            // A disconnected desktop may reconnect without restarting the Android
            // camera service. Release only the peer connection; keep the shared
            // CameraX source and video track alive for the next offer.
            val stale = synchronized(this) {
                peer.also { peer = null }
            }
            try { stale?.close() } catch (_: Exception) {}
            try { stale?.dispose() } catch (_: Exception) {}
        }
    }
    override fun onIceConnectionReceivingChange(receiving: Boolean) = Unit
    override fun onIceCandidate(candidate: IceCandidate) = Unit
    override fun onIceCandidatesRemoved(candidates: Array<IceCandidate>) = Unit
    override fun onAddStream(stream: MediaStream) = Unit
    override fun onRemoveStream(stream: MediaStream) = Unit
    override fun onDataChannel(dataChannel: DataChannel) = Unit
    override fun onRenegotiationNeeded() = Unit

    @Synchronized
    override fun close() {
        if (closed) return
        closed = true
        gatheringLatch?.countDown()
        gatheringLatch = null
        val activePeer = synchronized(this) { peer.also { peer = null } }
        try { activePeer?.close() } catch (_: Exception) {}
        try { activePeer?.dispose() } catch (_: Exception) {}
        try { videoSource.capturerObserver.onCapturerStopped() } catch (_: Exception) {}
        try { videoTrack.dispose() } catch (_: Exception) {}
        try { videoSource.dispose() } catch (_: Exception) {}
        try { factory.dispose() } catch (_: Exception) {}
        try { eglBase.release() } catch (_: Exception) {}
    }
}
