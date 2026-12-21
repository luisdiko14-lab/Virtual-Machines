plugins {
 id("com.android.application")
 id("org.jetbrains.kotlin.android")
}
val vName=providers.gradleProperty("appVersionName").orElse("1.1.0")
val vCode=providers.gradleProperty("appVersionCode").orElse("2")
val label=providers.gradleProperty("appLabel").orElse("NES Cloud")
val minApi=providers.gradleProperty("minSdkVersion").orElse("23")
val saveSeconds=providers.gradleProperty("autoSaveSeconds").orElse("30")
val saveEnabled=providers.gradleProperty("autoSaveEnabled").orElse("true")
val haptics=providers.gradleProperty("hapticsEnabled").orElse("true")
android {
 namespace="com.nescloud.android";compileSdk=35;buildFeatures{buildConfig=true}
 defaultConfig {
  applicationId="com.nescloud.android";minSdk=minApi.get().toInt();targetSdk=35
  versionCode=vCode.get().toInt();versionName=vName.get();manifestPlaceholders["appLabel"]=label.get()
  buildConfigField("int","AUTO_SAVE_SECONDS",saveSeconds.get())
  buildConfigField("boolean","AUTO_SAVE_ENABLED",saveEnabled.get())
  buildConfigField("boolean","HAPTICS_ENABLED",haptics.get())
 }
 compileOptions{sourceCompatibility=JavaVersion.VERSION_17;targetCompatibility=JavaVersion.VERSION_17}
 kotlinOptions{jvmTarget="17"}
 buildTypes{debug{applicationIdSuffix=".debug";versionNameSuffix="-debug"};release{signingConfig=signingConfigs.getByName("debug");isMinifyEnabled=false}}
 packaging{resources.excludes+=setOf("META-INF/DEPENDENCIES","META-INF/LICENSE*","META-INF/NOTICE*")}
}