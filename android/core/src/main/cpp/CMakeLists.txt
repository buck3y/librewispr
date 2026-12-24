cmake_minimum_required(VERSION 3.22)
project(sotto-sodium C)

# SODIUM: the unpacked release of libsodium, which core/build.gradle.kts fetches and checks. It is built with its own
# `configure`, the way its author does it for Android, because that finds out what the compiler and the processor can do.
# This also builds on a computer, for the tests that run there.
include(ExternalProject)
set(built ${CMAKE_CURRENT_BINARY_DIR}/libsodium)
set(compiler ${CMAKE_C_COMPILER})
if(ANDROID)
    string(REGEX REPLACE "-none-linux-android[0-9]*$" "-linux-android" host ${CMAKE_C_COMPILER_TARGET})
    set(compiler "${CMAKE_C_COMPILER} --target=${CMAKE_C_COMPILER_TARGET}")
    set(tools --host=${host} AR=${CMAKE_AR} RANLIB=${CMAKE_RANLIB} NM=${CMAKE_NM} STRIP=${CMAKE_STRIP})
endif()
find_program(MAKE make REQUIRED)
cmake_host_system_information(RESULT cores QUERY NUMBER_OF_LOGICAL_CORES)
if(cores GREATER 4)
    set(cores 4)
endif()
ExternalProject_Add(libsodium
    SOURCE_DIR ${SODIUM}
    BINARY_DIR ${built}/work
    PREFIX ${built}
    CONFIGURE_COMMAND sh ${SODIUM}/configure --prefix=${built} --disable-shared --enable-static --with-pic --enable-minimal ${tools} "CC=${compiler}" "CFLAGS=-Os -ffunction-sections"
    BUILD_COMMAND ${MAKE} -s -C src -j${cores}
    INSTALL_COMMAND ${MAKE} -s -C src install
    BUILD_BYPRODUCTS ${built}/lib/libsodium.a
    LOG_CONFIGURE ON LOG_BUILD ON LOG_INSTALL ON LOG_OUTPUT_ON_FAILURE ON)

add_library(sotto-sodium SHARED sodium.c)
add_dependencies(sotto-sodium libsodium)
target_compile_options(sotto-sodium PRIVATE -Wall -Wextra -fvisibility=hidden)
target_include_directories(sotto-sodium PRIVATE ${built}/include)
target_link_libraries(sotto-sodium PRIVATE ${built}/lib/libsodium.a)
if(ANDROID)
    target_link_options(sotto-sodium PRIVATE -Wl,--gc-sections -Wl,--exclude-libs,ALL -Wl,-z,max-page-size=16384)
else()
    target_include_directories(sotto-sodium PRIVATE ${JAVA}/include ${JAVA}/include/linux ${JAVA}/include/darwin)
endif()
