// The parts that have nothing to do with Android: clean-up, the personal dictionary, cutting at pauses, models, and sync.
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

// libsodium, from its author's release. The app builds it for phones, and the tests here for this computer. See src/main/cpp.
val sodium = configurations.create("sodium")
val unpackSodium = tasks.register<Sync>("unpackSodium") {
    from(tarTree(sodium.elements.map { it.single() })) {
        eachFile { path = path.substringAfter('/') }
        includeEmptyDirs = false
    }
    into(layout.buildDirectory.dir("sodium"))
}
val hostSodium = tasks.register<Exec>("hostSodium") {
    dependsOn(unpackSodium)
    val out = layout.buildDirectory.dir("host-sodium").get().asFile
    val source = layout.projectDirectory.dir("src/main/cpp").asFile
    inputs.dir(source)
    inputs.files(sodium)
    outputs.file(File(out, "libsotto-sodium.so"))
    val sdk = providers.environmentVariable("ANDROID_HOME").map { "$it/cmake/3.31.5/bin/cmake" }.filter { File(it).exists() }
    val cmake = sdk.getOrElse("cmake")
    val java = System.getProperty("java.home")
    commandLine("sh", "-c", "'$cmake' -S '$source' -B '$out' -DCMAKE_BUILD_TYPE=Release '-DSODIUM=${unpackSodium.get().destinationDir}' '-DJAVA=$java' && '$cmake' --build '$out'")
}

dependencies {
    "sodium"("jedisct1:libsodium:${libs.versions.sodium.get()}@tar.gz")
    testImplementation(libs.junit)
    testImplementation(libs.sqlite.jdbc)
    testImplementation(libs.icu4j)
}

tasks.test {
    dependsOn(hostSodium)
    systemProperty("java.library.path", layout.buildDirectory.dir("host-sodium").get().asFile.path)
    systemProperty("sotto.testdata", rootDir.resolve("../tests/data").path)
    maxHeapSize = "1g"
    testLogging { events("failed", "skipped") }
}

// These tests also run on Android, whose regular expressions and rounding are not Java's. See app/build.gradle.kts.
sourceSets.test {
    kotlin.srcDir("src/sharedTest/kotlin")
    resources.srcDir("src/sharedTest/resources")
}

// How to start the phone that android/tools/sync_test.py lets the desktop app meet: src/test/kotlin/sotto/core/sync/Puppet.kt.
val puppet = tasks.register("puppet") {
    dependsOn("testClasses", hostSodium)
    val path = sourceSets.test.get().runtimeClasspath
    val native = layout.buildDirectory.dir("host-sodium").get().asFile
    val out = layout.buildDirectory.file("puppet.txt").get().asFile
    val java = "${System.getProperty("java.home")}/bin/java"
    inputs.files(path)
    outputs.file(out)
    doLast { out.writeText(listOf(java, "-Xmx256m", "-Djava.library.path=$native", "-Dorg.sqlite.tmpdir=${out.parent}", "-cp", path.asPath, "sotto.core.sync.PuppetKt").joinToString("\n")) }
}
