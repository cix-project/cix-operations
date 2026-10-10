cmake_minimum_required(VERSION 3.21)
project(cix_blosc2_schunk_consumer LANGUAGES C)
# Reuse the unchanged adapter project; never enable its old block contract.
set(CIX_BLOSC2_BUILD_CONTRACT_TEST OFF CACHE BOOL "" FORCE)
add_subdirectory("${CMAKE_CURRENT_LIST_DIR}/.." "${CMAKE_CURRENT_BINARY_DIR}/adapter")
add_executable(cix_blosc2_schunk_consumer main.c)
target_compile_features(cix_blosc2_schunk_consumer PRIVATE c_std_11)
target_include_directories(cix_blosc2_schunk_consumer PRIVATE
    "${BLOSC2_INCLUDE_DIR}" "${CMAKE_CURRENT_LIST_DIR}/../include")
target_compile_definitions(cix_blosc2_schunk_consumer PRIVATE
    CIX_SCHUNK_CODEC_ID=${CIX_BLOSC2_EXPERIMENTAL_CODEC_ID})
target_link_libraries(cix_blosc2_schunk_consumer PRIVATE cix_blosc2_adapter "${BLOSC2_LIBRARY}")
get_filename_component(_blosc_libdir "${BLOSC2_LIBRARY}" DIRECTORY)
get_filename_component(_native_libdir "${CIX_NATIVE_LIBRARY}" DIRECTORY)
# Explicit read-only provider references: this example makes no relocation claim.
if(UNIX AND NOT APPLE)
    # Load the selected SDK directly; the unchanged adapter has its own RUNPATH.
    target_link_libraries(cix_blosc2_schunk_consumer PRIVATE
        "-Wl,--no-as-needed" "${CIX_NATIVE_LIBRARY}" "-Wl,--as-needed")
    set_target_properties(cix_blosc2_schunk_consumer PROPERTIES
        INSTALL_RPATH "$ORIGIN/../lib;${_blosc_libdir};${_native_libdir}")
endif()
install(TARGETS cix_blosc2_schunk_consumer RUNTIME DESTINATION bin)
