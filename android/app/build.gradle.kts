import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

val wicamVersion = rootProject.file("../VERSION").readText().trim().also {
    require(Regex("\\d+\\.\\d+\\.\\d+").matches(it)) { "VERSION must use MAJOR.MINOR.PATCH" }
}
val wicamVersionCode = rootProject.file("../VERSION_CODE").readText().trim().toInt().also {
    require(it > 0) { "VERSION_CODE must be a positive integer" }
}

android {
    namespace = "com.plamezz.wicam"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.plamezz.wicam"
        minSdk = 26
        targetSdk = 35
        versionCode = wicamVersionCode
        versionName = wicamVersion
        val repo = System.getenv("GITHUB_REPOSITORY") ?: "Hero-Entertainment114/WiCam"
        buildConfigField("String", "UPDATE_REPO", "\"$repo\"")
    }

    buildFeatures { buildConfig = true }

    // A stable key is required: Android refuses updates signed with a different key.
    val keystorePath = System.getenv("WICAM_KEYSTORE")
    signingConfigs {
        if (keystorePath != null) create("release") {
            storeFile = file(keystorePath)
            storePassword = System.getenv("WICAM_KEYSTORE_PASSWORD")
            keyAlias = System.getenv("WICAM_KEY_ALIAS")
            keyPassword = System.getenv("WICAM_KEY_PASSWORD")
        }
    }
    buildTypes {
        release {
            signingConfig = signingConfigs.findByName("release")
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
            ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a") }
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

}

// Kotlin 2.3+ requires the typed compilerOptions DSL.
kotlin {
    compilerOptions {
        jvmTarget.set(JvmTarget.JVM_17)
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.16.0")
    implementation("androidx.activity:activity-ktx:1.10.1")
    implementation("androidx.camera:camera-core:1.6.2")
    implementation("androidx.camera:camera-camera2:1.6.2")
    implementation("androidx.camera:camera-lifecycle:1.6.2")
    implementation("androidx.camera:camera-view:1.6.2")
    implementation("androidx.lifecycle:lifecycle-service:2.9.4")
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
    // Experimental Local WebRTC video transport (LAN only in this prototype).
    implementation("io.github.webrtc-sdk:android:150.7871.10")
}
