cmake_minimum_required(VERSION 3.22)
project(writer LANGUAGES C CXX)

# LLAMA: the unpacked source of llama.cpp. app/build.gradle.kts fetches it.
# This also builds on a computer, as a program for trying things out: see host.cpp.
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# A few at a time: some of these files take a gigabyte to compile.
set_property(GLOBAL PROPERTY JOB_POOLS compile=4)
set(CMAKE_JOB_POOL_COMPILE compile)

set(LLAMA_BUILD_NUMBER 13683)
set(LLAMA_BUILD_COMMIT sotto)
set(LLAMA_ALL_WARNINGS OFF)
set(LLAMA_BUILD_COMMON OFF)
set(LLAMA_OPENSSL OFF)
set(BUILD_SHARED_LIBS ON)
set(GGML_NATIVE OFF)
set(GGML_LLAMAFILE OFF)
set(GGML_OPENMP OFF) # its own threads do as well, and need no other library
# One library for each generation of processors, and the best one is picked when the app runs.
set(GGML_BACKEND_DL ON)
set(GGML_CPU_ALL_VARIANTS ON)
add_subdirectory(${LLAMA} llama EXCLUDE_FROM_ALL)

if(ANDROID)
    add_library(writer SHARED writer.cpp jni.cpp)
    target_link_options(writer PRIVATE -Wl,--gc-sections)
else()
    add_executable(writer writer.cpp host.cpp)
endif()
target_compile_options(writer PRIVATE -Wall -Wextra)
target_link_libraries(writer PRIVATE llama ggml ggml-base ${CMAKE_DL_LIBS})
# Nothing links to these. They are opened by name.
get_property(variants DIRECTORY ${LLAMA}/ggml/src PROPERTY BUILDSYSTEM_TARGETS)
list(FILTER variants INCLUDE REGEX "^ggml-cpu-")
list(FILTER variants EXCLUDE REGEX "-feats$")
if(ANDROID) # x86-64 is only for the emulator, and armv9.2's matrix instructions aren't used by this model
    list(FILTER variants INCLUDE REGEX "(armv8.*|armv9\\.0_1|x64|sse42|haswell)$")
else()
    list(FILTER variants INCLUDE REGEX "(x64|haswell|zen4)$")
endif()
add_dependencies(writer ${variants})
