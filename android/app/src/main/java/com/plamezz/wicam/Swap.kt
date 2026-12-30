package com.plamezz.wicam

import android.os.Handler
import android.os.Looper

/** Role swap between the two devices of a paired session. */
object Swap {
    class Offer(val host: String, val port: Int, val token: String, val fingerprint: String)

    @Volatile var requested = false
    @Volatile var lastPoll = 0L
    /** Set while the app is visible; Android cannot switch roles from the background. */
    @Volatile var listener: ((Offer) -> Unit)? = null

    /** Used by the streaming service when the app is not on screen. */
    @Volatile var background: (() -> Unit)? = null
    @Volatile var pending: Offer? = null

    fun offer(query: Map<String, String>, clientHost: String): Boolean {
        val receiver = listener
        val notify = background
        if (receiver == null && notify == null) return false
        val token = query["peer"]?.takeIf { it.matches(Regex("[A-Za-z0-9]+")) } ?: return false
        val fingerprint = query["fp"]?.takeIf { it.matches(Regex("[0-9a-f]{64}")) } ?: return false
        val port = query["port"]?.toIntOrNull()?.takeIf { it in 1..65535 } ?: return false
        val host = if (query["host"] == "127.0.0.1") "127.0.0.1" else clientHost
        requested = false
        // Delayed so the reply is sent before the server on this phone stops.
        val offer = Offer(host, port, token, fingerprint)
        Handler(Looper.getMainLooper()).postDelayed({
            if (receiver != null) receiver(offer) else { pending = offer; notify?.invoke() }
        }, 400)
        return true
    }
}
