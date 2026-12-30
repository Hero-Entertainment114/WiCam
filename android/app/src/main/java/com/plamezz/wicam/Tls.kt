package com.plamezz.wicam

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.net.Socket
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.MessageDigest
import java.security.cert.X509Certificate
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import javax.net.ssl.X509TrustManager

/** This phone's TLS identity (key never leaves Android Keystore) and certificate pinning. */
object Tls {
    private const val ALIAS = "wicam_tls"

    private val keyStore: KeyStore by lazy {
        KeyStore.getInstance("AndroidKeyStore").apply {
            load(null)
            if (!containsAlias(ALIAS)) {
                KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore").apply {
                    initialize(KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_SIGN)
                        .setDigests(KeyProperties.DIGEST_NONE, KeyProperties.DIGEST_SHA256,
                            KeyProperties.DIGEST_SHA384, KeyProperties.DIGEST_SHA512)
                        .build())
                    generateKeyPair()
                }
            }
        }
    }

    private val server: SSLContext by lazy {
        val managers = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm())
        managers.init(keyStore, null)
        SSLContext.getInstance("TLS").apply { init(managers.keyManagers, null, null) }
    }

    val code: String get() = codeFor(keyStore.getCertificate(ALIAS).encoded)

    fun codeFor(der: ByteArray): String = MessageDigest.getInstance("SHA-256").digest(der).take(8)
        .joinToString("") { "%02X".format(it) }.chunked(4).joinToString("-")

    fun fingerprint(der: ByteArray): String =
        MessageDigest.getInstance("SHA-256").digest(der).joinToString("") { "%02x".format(it) }

    val ownFingerprint: String get() = fingerprint(keyStore.getCertificate(ALIAS).encoded)

    fun wrap(client: Socket): SSLSocket =
        (server.socketFactory.createSocket(client, null, client.port, true) as SSLSocket)
            .apply {
                useClientMode = false
                enableModernTls()
            }

    private fun SSLSocket.enableModernTls() {
        val allowed = supportedProtocols.filter { it == "TLSv1.3" || it == "TLSv1.2" }
        if (allowed.isEmpty()) throw java.security.GeneralSecurityException("Thiết bị không hỗ trợ TLS 1.2 trở lên")
        enabledProtocols = allowed.toTypedArray()
    }

    /** pin == null is only for reading the certificate to show its code; no data is sent then. */
    fun client(pin: ByteArray?, seen: (ByteArray) -> Unit = {}): SSLContext {
        val trust = object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<X509Certificate>, type: String) {
                throw java.security.cert.CertificateException("unused")
            }
            override fun checkServerTrusted(chain: Array<X509Certificate>, type: String) {
                val der = chain.first().encoded
                if (pin != null && !pin.contentEquals(der)) throw java.security.cert.CertificateException("Sai chứng chỉ")
                seen(der)
            }
            override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
        }
        return SSLContext.getInstance("TLS").apply { init(null, arrayOf(trust), null) }
    }
}
