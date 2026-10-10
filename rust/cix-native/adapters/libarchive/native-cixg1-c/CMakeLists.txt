cmake_minimum_required(VERSION 3.21)
project(cix_optional_libarchive_c VERSION 1.0.0 LANGUAGES C CXX)
include(GNUInstallDirs)
include(CMakePackageConfigHelpers)
find_package(CIX 0.1 CONFIG REQUIRED)
find_package(LibArchive REQUIRED)
add_library(cix_libarchive_c SHARED cix_libarchive_c.cpp)
set_target_properties(cix_libarchive_c PROPERTIES
    WINDOWS_EXPORT_ALL_SYMBOLS ON EXPORT_NAME bridge
    VERSION "${PROJECT_VERSION}" SOVERSION 1)
if(UNIX AND NOT APPLE)
    set_property(TARGET cix_libarchive_c PROPERTY INSTALL_RPATH "$ORIGIN")
elseif(APPLE)
    set_property(TARGET cix_libarchive_c PROPERTY INSTALL_RPATH "@loader_path")
endif()
target_include_directories(cix_libarchive_c
    PRIVATE "${CMAKE_CURRENT_LIST_DIR}/../native-cixg1"
    PUBLIC "$<BUILD_INTERFACE:${CMAKE_CURRENT_LIST_DIR}>"
           "$<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>")
target_link_libraries(cix_libarchive_c PUBLIC CIX::native LibArchive::LibArchive)
target_compile_features(cix_libarchive_c PRIVATE cxx_std_17)
add_executable(cix_libarchive_c_consumer consumer.c)
target_link_libraries(cix_libarchive_c_consumer PRIVATE cix_libarchive_c)
target_compile_features(cix_libarchive_c_consumer PRIVATE c_std_11)
enable_testing()
add_test(NAME cix_libarchive_c_consumer COMMAND cix_libarchive_c_consumer)
set(_config_dir "${CMAKE_INSTALL_LIBDIR}/cmake/CIXLibArchive")
configure_package_config_file(CIXLibArchiveConfig.cmake.in
    "${CMAKE_CURRENT_BINARY_DIR}/CIXLibArchiveConfig.cmake"
    INSTALL_DESTINATION "${_config_dir}")
write_basic_package_version_file("${CMAKE_CURRENT_BINARY_DIR}/CIXLibArchiveConfigVersion.cmake"
    VERSION "${PROJECT_VERSION}" COMPATIBILITY SameMajorVersion)
install(TARGETS cix_libarchive_c EXPORT CIXLibArchiveTargets
    LIBRARY DESTINATION "${CMAKE_INSTALL_LIBDIR}"
    RUNTIME DESTINATION "${CMAKE_INSTALL_BINDIR}"
    ARCHIVE DESTINATION "${CMAKE_INSTALL_LIBDIR}")
install(EXPORT CIXLibArchiveTargets FILE CIXLibArchiveTargets.cmake
    NAMESPACE CIXLibArchive:: DESTINATION "${_config_dir}")
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/CIXLibArchiveConfig.cmake"
              "${CMAKE_CURRENT_BINARY_DIR}/CIXLibArchiveConfigVersion.cmake"
    DESTINATION "${_config_dir}")
install(FILES cix_libarchive_c.h DESTINATION "${CMAKE_INSTALL_INCLUDEDIR}")
install(FILES README.md consumer.c DESTINATION "${CMAKE_INSTALL_DOCDIR}")
