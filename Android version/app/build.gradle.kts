plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "com.obliphur.oit"
    compileSdk = 35
    sourceSets["main"].assets.srcDir(rootProject.file("../visuals"))

    defaultConfig {
        applicationId = "com.obliphur.oit"
        minSdk = 29
        targetSdk = 35
        // 发布单体 APK 只带手机常用的 ARM ABI；模拟器可通过 Android Studio 部署对应构建。
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a") }
        versionCode = 1202
        // 开发者模式只在本地构建里有; 公开发布版 (release.py 用 -PpublicRelease=true 编译) 没有 (MECHANICS 3.5)
        buildConfigField("boolean", "DEV_BUILD", (project.findProperty("publicRelease") != "true").toString())
        // 用户试学结束后可用 -PcourseStage0TrialOnly=false 开放后续素养课程阶段。
        buildConfigField("boolean", "STAGE0_TRIAL_ONLY", (project.findProperty("courseStage0TrialOnly") != "false").toString())
        // 和 GitHub 上发布的版本号比较 (见 service/Updater.kt); 桌面版是 config.APP_VERSION
        versionName = "1.0.1202"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            // 自用安装包: 没有单独的发布签名时用调试签名, 方便直接安装
            signingConfig = signingConfigs.getByName("debug")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    testOptions {
        unitTests.isReturnDefaultValues = true
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(composeBom)
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("net.java.dev.jna:jna:5.16.0@aar")
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.20.0")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
}
