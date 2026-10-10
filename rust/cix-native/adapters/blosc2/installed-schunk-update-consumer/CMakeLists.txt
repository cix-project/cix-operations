cmake_minimum_required(VERSION 3.21)
project(cix_blosc2_schunk_update_consumer LANGUAGES C)

if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux")
    message(FATAL_ERROR "This consumer is scoped to the private installed Linux host")
endif()
if(CMAKE_SKIP_RPATH OR CMAKE_SKIP_INSTALL_RPATH)
    message(FATAL_ERROR "Explicit selected-provider RPATH is required")
endif()

set(BLOSC2_INCLUDE_DIR "" CACHE PATH "Absolute installed directory containing blosc2.h")
set(BLOSC2_LIBRARY "" CACHE FILEPATH "Absolute selected libblosc2.so.3.3.2")
set(CIX_NATIVE_INCLUDE_DIR "" CACHE PATH "Absolute selected installed directory containing cix.h")
set(CIX_NATIVE_LIBRARY "" CACHE FILEPATH "Absolute selected libcix_native shared library")
set(CIX_BLOSC2_ADAPTER_INCLUDE_DIR "" CACHE PATH
    "Absolute installed directory containing cix_blosc2_adapter.h")
set(CIX_BLOSC2_ADAPTER_LIBRARY "" CACHE FILEPATH
    "Absolute existing installed libcix_blosc2_adapter shared library")
set(CIX_BLOSC2_EXPERIMENTAL_CODEC_ID "" CACHE STRING "Explicit retained local codec ID 240")

if(NOT CIX_BLOSC2_EXPERIMENTAL_CODEC_ID STREQUAL "240")
    message(FATAL_ERROR "Set the explicit retained local experimental codec ID to 240")
endif()

foreach(pair IN ITEMS
        "BLOSC2_INCLUDE_DIR|blosc2.h"
        "CIX_NATIVE_INCLUDE_DIR|cix.h"
        "CIX_BLOSC2_ADAPTER_INCLUDE_DIR|cix_blosc2_adapter.h")
    string(REPLACE "|" ";" fields "${pair}")
    list(GET fields 0 variable)
    list(GET fields 1 header)
    if(NOT IS_ABSOLUTE "${${variable}}" OR NOT EXISTS "${${variable}}/${header}")
        message(FATAL_ERROR "${variable} must name the existing absolute installed header directory")
    endif()
endforeach()

function(require_provider variable expected)
    if(NOT IS_ABSOLUTE "${${variable}}" OR NOT EXISTS "${${variable}}" OR
            IS_DIRECTORY "${${variable}}")
        message(FATAL_ERROR "${variable} must name an existing absolute shared library")
    endif()
    file(SHA256 "${${variable}}" actual)
    if(NOT actual STREQUAL expected)
        message(FATAL_ERROR "${variable} differs from the selected read-only candidate identity")
    endif()
endfunction()

require_provider(BLOSC2_LIBRARY
    "17e142a2904899a2274faa248a205a116738ede3c9a9b667cc493b4e4c04312a")
require_provider(CIX_BLOSC2_ADAPTER_LIBRARY
    "f279c5272499961ef78686053039783fd4249a868ec168ca313a40e9ed85fd59")
require_provider(CIX_NATIVE_LIBRARY
    "c950448f909f194e47d7afaa127541bf59acd3db443b1379a08d19f4792b9255")

file(READ "${BLOSC2_INCLUDE_DIR}/blosc2.h" blosc_header)
if(NOT blosc_header MATCHES
        "#define[ \t]+BLOSC2_VERSION_STRING[ \t]+\"3\\.3\\.2\"")
    message(FATAL_ERROR "The selected Blosc2 header must declare exact version 3.3.2")
endif()

add_executable(cix_blosc2_schunk_update_consumer main.c)
target_compile_features(cix_blosc2_schunk_update_consumer PRIVATE c_std_11)
target_include_directories(cix_blosc2_schunk_update_consumer PRIVATE
    "${BLOSC2_INCLUDE_DIR}" "${CIX_BLOSC2_ADAPTER_INCLUDE_DIR}")
target_compile_definitions(cix_blosc2_schunk_update_consumer PRIVATE
    CIX_SCHUNK_CODEC_ID=${CIX_BLOSC2_EXPERIMENTAL_CODEC_ID})
if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
    target_compile_options(cix_blosc2_schunk_update_consumer PRIVATE
        -Wall -Wextra -Wpedantic)
endif()

# Keep the selected SDK as a direct dependency. Reuse the installed adapter;
# this directory does not rebuild, install or modify any provider.
target_link_libraries(cix_blosc2_schunk_update_consumer PRIVATE
    "-Wl,--no-as-needed"
    "${CIX_NATIVE_LIBRARY}"
    "${CIX_BLOSC2_ADAPTER_LIBRARY}"
    "${BLOSC2_LIBRARY}"
    "-Wl,--as-needed")

get_filename_component(blosc_dir "${BLOSC2_LIBRARY}" DIRECTORY)
get_filename_component(adapter_dir "${CIX_BLOSC2_ADAPTER_LIBRARY}" DIRECTORY)
get_filename_component(native_dir "${CIX_NATIVE_LIBRARY}" DIRECTORY)
set(provider_rpath "${native_dir};${adapter_dir};${blosc_dir}")
set_target_properties(cix_blosc2_schunk_update_consumer PROPERTIES
    BUILD_WITH_INSTALL_RPATH TRUE
    BUILD_RPATH "${provider_rpath}"
    INSTALL_RPATH "${provider_rpath}"
    INSTALL_RPATH_USE_LINK_PATH FALSE)
install(TARGETS cix_blosc2_schunk_update_consumer RUNTIME DESTINATION bin)
