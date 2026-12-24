plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
}

fun setting(name: String) = providers.gradleProperty("sotto.$name").get()

android {
    // The code's own package. It never shows, so it can stay when the app's name or ID changes.
    namespace = "sotto.android"
    compileSdk {
        version = release(37) { minorApiLevel = 2 }
    }
    buildToolsVersion = "37.0.0"
    ndkVersion = "29.0.14206865"

    defaultConfig {
        applicationId = setting("applicationId")
        minSdk = 28
        targetSdk = 37
        versionName = setting("versionName")
        versionCode = setting("versionCode").toInt()
        buildConfigField("String", "REPOSITORY", "\"${setting("repository")}\"")
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        externalNativeBuild {
            cmake {
                // Always optimised: without that, a model takes minutes.
                arguments += listOf("-DLLAMA=${layout.buildDirectory.dir("llama").get().asFile}", "-DSODIUM=${project(":core").layout.buildDirectory.dir("sodium").get().asFile}", "-DCMAKE_BUILD_TYPE=Release", "-DANDROID_STL=c++_shared")
            }
        }
    }

    buildTypes {
        debug {
            ndk { abiFilters += listOf("arm64-v8a", "x86_64") } // phones, and the emulator
        }
        release {
            ndk { abiFilters += "arm64-v8a" }
            // Unsigned: the owner signs it. See README.md.
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "keep.pro")
        }
    }

    externalNativeBuild {
        cmake {
            path = file("src/main/cpp/CMakeLists.txt")
            version = "3.31.5"
        }
    }

    buildFeatures {
        aidl = true
        compose = true
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    sourceSets {
        // The desktop app's fonts, with their licences, from their own folder.
        getByName("main").assets.directories.add("../../sotto/ui/fonts")
        getByName("androidTest") {
            assets.directories.add("../../tests/data")
            // The rules again, on Android's own regular expressions.
            kotlin.directories.add("../core/src/sharedTest/kotlin")
            resources.directories.add("../core/src/sharedTest/resources")
        }
    }

    packaging {
        resources.excludes += listOf("META-INF/*.version", "META-INF/{AL2.0,LGPL2.1}", "DebugProbesKt.bin", "kotlin-tooling-metadata.json")
    }

    lint {
        abortOnError = true
        checkDependencies = true
        // New library versions are chosen on purpose, not because a build noticed them.
        disable += listOf("GradleDependency", "NewerVersionAvailable", "AndroidGradlePluginVersion")
    }
}

kotlin {
    compilerOptions { jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17 }
}

// llama.cpp, of which only the library itself is needed.
val llama = configurations.create("llama")
val unpackLlama = tasks.register<Sync>("unpackLlama") {
    // It makes one library for each generation of processors. These are the ones for phones, and for the emulator.
    val processors = setOf("android_armv8.0_1", "android_armv8.2_1", "android_armv8.2_2", "android_armv8.6_1", "android_armv9.0_1", "x64", "sse42", "haswell")
    val made = Regex("""ggml_add_cpu_backend_variant\(([^\s)]+)""")
    inputs.property("processors", processors)
    from(tarTree(llama.elements.map { it.single() })) {
        include("*/CMakeLists.txt", "*/LICENSE", *listOf("cmake", "ggml", "include", "licenses", "src", "vendor").map { "*/$it/**" }.toTypedArray())
        filesMatching("*/ggml/src/CMakeLists.txt") { filter { line -> line.takeIf { made.find(it)?.let { m -> m.groupValues[1] in processors } ?: true }.orEmpty() } }
        eachFile { path = path.substringAfter('/') }
        includeEmptyDirs = false
    }
    into(layout.buildDirectory.dir("llama"))
}
tasks.matching { it.name.startsWith("configureCMake") }.configureEach { dependsOn(unpackLlama, ":core:unpackSodium") }

dependencies {
    llama("ggml-org:llama.cpp:${libs.versions.llama.get()}@tar.gz")
    implementation(project(":core"))
    implementation(variantOf(libs.sherpa.onnx) { artifactType("aar") })
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.foundation)
    implementation(libs.activity.compose)
    implementation(libs.zxing) // reads the QR code for sync

    androidTestImplementation(libs.test.runner)
    androidTestImplementation(libs.test.junit)
    androidTestImplementation(libs.uiautomator)
}
