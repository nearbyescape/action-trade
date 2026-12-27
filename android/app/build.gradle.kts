plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Signing details stay outside the code. Without them the release build is left unsigned.
val keyFile = System.getenv("ACTION_TRADE_KEYSTORE")

android {
    namespace = "com.actiontrade.app"
    compileSdk = 35
    defaultConfig {
        applicationId = "com.actiontrade.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 2
        versionName = "1.0.1"
    }
    signingConfigs {
        if (keyFile != null) create("release") {
            storeFile = file(keyFile)
            storePassword = System.getenv("ACTION_TRADE_KEY_PASSWORD")
            keyAlias = "actiontrade"
            keyPassword = System.getenv("ACTION_TRADE_KEY_PASSWORD")
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfig = signingConfigs.findByName("release")
            buildConfigField("boolean", "REPLAY", "false")
        }
        debug { applicationIdSuffix = ".debug"; buildConfigField("boolean", "REPLAY", "true") }
        // The release code, but able to read a replay of old prices, for testing on an emulator.
        create("trial") { initWith(getByName("release")); applicationIdSuffix = ".trial"; signingConfig = signingConfigs.getByName("debug"); buildConfigField("boolean", "REPLAY", "true") }
    }
    buildFeatures { buildConfig = true }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    lint { abortOnError = true; disable += listOf("GradleDependency", "AndroidGradlePluginVersion", "OldTargetApi") }
}

kotlin { compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) } }

// The screens, chart library, news dates and three-year record come from the web version, so there is one copy to maintain.
abstract class SharedAssets : DefaultTask() {
    @get:InputDirectory abstract val web: DirectoryProperty
    @get:InputFiles abstract val data: ConfigurableFileCollection
    @get:OutputDirectory abstract val out: DirectoryProperty
    @get:javax.inject.Inject abstract val files: FileSystemOperations
    @TaskAction fun run() {
        files.sync {
            into(out)
            from(web) { into("www/shared"); include("app.js", "style.css", "vendor/**") }
            from(data) { into("data") }
        }
    }
}
val shared = tasks.register<SharedAssets>("sharedAssets") {
    web.set(rootProject.layout.projectDirectory.dir("../action_trade/web"))
    data.from(rootProject.file("../action_trade/calendar.json"), rootProject.file("../action_trade/history.json"))
}
androidComponents { onVariants { it.sources.assets?.addGeneratedSourceDirectory(shared, SharedAssets::out) } }

dependencies {
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20250517")
}

tasks.withType<Test>().configureEach {
    inputs.file(rootProject.file("../action_trade/calendar.json"))
    systemProperty("calendar", rootProject.file("../action_trade/calendar.json").path)
    System.getenv("PARITY_DIR")?.let { systemProperty("parity", it) }
    testLogging { events("passed", "failed"); showStandardStreams = true; exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL }
}
