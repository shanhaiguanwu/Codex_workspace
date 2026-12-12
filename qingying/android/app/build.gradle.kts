import java.util.Properties

plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

val localSigning = Properties()
val signingRoot = providers.gradleProperty("qingyingSigningRoot")
    .orElse(providers.gradleProperty("QINGYINGSIGNINGROOT"))
    .map { rootProject.file(it) }.getOrElse(rootProject.file(".."))
val localSigningFile = signingRoot.resolve(".local/release-signing.properties")
if (signingRoot != rootProject.file("..")) {
    require(localSigningFile.isFile) { "Missing release signing configuration" }
}
if (localSigningFile.isFile) localSigningFile.inputStream().use { localSigning.load(it) }
// Opt-in side-by-side builds for reviewing UI without replacing an installation
// signed with a release key that is unavailable on this machine.
val layoutPreview = providers.gradleProperty("qingyingLayoutPreview")
    .orElse(providers.gradleProperty("QINGYINGLAYOUTPREVIEW"))
    .orNull == "true"

android {
    namespace = "app.qingying.qingying"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {
        // TODO: Specify your own unique Application ID (https://developer.android.com/studio/build/application-id.html).
        applicationId = "app.qingying.qingying"
        if (layoutPreview) applicationIdSuffix = ".layoutpreview"
        manifestPlaceholders["appLabel"] = if (layoutPreview) "清影·布局预览" else "清影"
        // You can update the following values to match your application needs.
        // For more information, see: https://flutter.dev/to/review-gradle-config.
        minSdk = 24
        targetSdk = flutter.targetSdkVersion
        // Uses the version code from pubspec.yaml. When using split APKs, 1000 * ABI_VERSION
        // is added automatically by Flutter. (https://developer.android.com/studio/build/configure-apk-splits#configure-APK-versions)
        // You can force using the value of versionCode by specifying the `-P force-version-code-ignoring-abi=true`
        // flag during build.
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    signingConfigs {
        if (localSigningFile.isFile) {
            create("localRelease") {
                storeFile = signingRoot.resolve(localSigning.getProperty("storeFile"))
                storePassword = localSigning.getProperty("storePassword")
                keyAlias = localSigning.getProperty("keyAlias")
                keyPassword = localSigning.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfig = signingConfigs.getByName(if (localSigningFile.isFile) "localRelease" else "debug")
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

flutter {
    source = "../.."
}
