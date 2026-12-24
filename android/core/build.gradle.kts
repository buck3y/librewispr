// The parts that have nothing to do with Android: clean-up, the personal dictionary, cutting at pauses, and models.
plugins {
    alias(libs.plugins.kotlin.jvm)
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
        allWarningsAsErrors = true
    }
}

java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}

// The word list the desktop app uses, from its own folder, so there is only one.
tasks.processResources {
    from("../../sotto/data/common-en.txt") { into("sotto") }
}

dependencies {
    testImplementation(libs.junit)
}

tasks.test {
    systemProperty("sotto.testdata", rootDir.resolve("../tests/data").path)
    maxHeapSize = "1g"
    testLogging { events("failed", "skipped") }
}

// These tests also run on Android, whose regular expressions and rounding are not Java's. See app/build.gradle.kts.
sourceSets.test {
    kotlin.srcDir("src/sharedTest/kotlin")
    resources.srcDir("src/sharedTest/resources")
}
