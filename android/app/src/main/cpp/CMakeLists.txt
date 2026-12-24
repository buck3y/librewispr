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
# One library for each generation of processors, and the best one is opened when the app runs.
set(GGML_BACKEND_DL ON)
set(GGML_CPU_ALL_VARIANTS ON)
add_subdirectory(${LLAMA} llama)

if(ANDROID)
    # The cryptography for sync, a library of its own.
    add_subdirectory(${CMAKE_CURRENT_SOURCE_DIR}/../../../../core/src/main/cpp sodium)
    add_library(writer SHARED writer.cpp jni.cpp)
    target_link_options(writer PRIVATE -Wl,--gc-sections)
else()
    add_executable(writer writer.cpp host.cpp)
endif()
target_compile_options(writer PRIVATE -Wall -Wextra -Wno-deprecated-declarations) # it is pinned to one version of llama.cpp
target_link_libraries(writer PRIVATE llama ggml ggml-base ${CMAKE_DL_LIBS})
