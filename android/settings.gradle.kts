pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

dependencyResolutionManagement {
    repositoriesMode = RepositoriesMode.FAIL_ON_PROJECT_REPOS
    repositories {
        google()
        mavenCentral()
        // sherpa-onnx publishes its Android library as a file on its GitHub releases.
        // gradle/verification-metadata.xml pins its SHA-256.
        exclusiveContent {
            forRepository {
                ivy("https://github.com/k2-fsa/sherpa-onnx/releases/download") {
                    patternLayout { artifact("v[revision]/[module]-[revision].[ext]") }
                    metadataSources { artifact() }
                }
            }
            filter { includeGroup("k2-fsa") }
        }
        // The source of llama.cpp, which is built into the app. Its checksum is pinned as well.
        exclusiveContent {
            forRepository {
                ivy("https://github.com/ggml-org/llama.cpp/archive/refs/tags") {
                    patternLayout { artifact("[revision].[ext]") }
                    metadataSources { artifact() }
                }
            }
            filter { includeGroup("ggml-org") }
        }
        // And that of libsodium, as released by its author.
        exclusiveContent {
            forRepository {
                ivy("https://github.com/jedisct1/libsodium/releases/download") {
                    patternLayout { artifact("[revision]-RELEASE/[module]-[revision].[ext]") }
                    metadataSources { artifact() }
                }
            }
            filter { includeGroup("jedisct1") }
        }
    }
}

rootProject.name = "sotto-android"
include(":core", ":app")
