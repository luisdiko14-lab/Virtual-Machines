plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

val configuredVersionName = providers.gradleProperty("appVersionName").orElse("1.0.0")
val configuredVersionCode = providers.gradleProperty("appVersionCode").orElse("1")
val configuredAppLabel = providers.gradleProperty("appLabel").orElse("NES Cloud")
val configuredMinSdk = providers.gradleProperty("minSdkVersion").orElse("23")
val configuredAutoSaveSeconds = providers.gradleProperty("autoSaveSeconds").orElse("30")
val configuredAutoSaveEnabled = providers.gradleProperty("autoSaveEnabled").orElse("true")

android {
    namespace = "com.nescloud.android"
    compileSdk = 35
    buildFeatures { buildConfig = true }

    defaultConfig {
        applicationId = "com.nescloud.android"
        minSdk = configuredMinSdk.get().toInt()
        targetSdk = 35
        versionCode = configuredVersionCode.get().toInt()
        versionName = configuredVersionName.get()
        manifestPlaceholders["appLabel"] = configuredAppLabel.get()
        buildConfigField("int", "AUTO_SAVE_SECONDS", "${configuredAutoSaveSeconds.get()}")
        buildConfigField("boolean", "AUTO_SAVE_ENABLED", "${configuredAutoSaveEnabled.get()}")
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }

    buildTypes {
        debug { applicationIdSuffix = ".debug"; versionNameSuffix = "-debug" }
        release {
            // CI release APK is signed with the standard debug key for sideload testing.
            // Use a private release keystore before publishing to an app store.
            signingConfig = signingConfigs.getByName("debug")
            isMinifyEnabled = false
        }
    }
    packaging { resources.excludes += setOf("META-INF/DEPENDENCIES", "META-INF/LICENSE*", "META-INF/NOTICE*") }
}
