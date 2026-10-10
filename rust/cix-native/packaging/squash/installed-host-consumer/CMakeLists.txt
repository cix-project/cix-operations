# SPDX-License-Identifier: MIT
cmake_minimum_required(VERSION 3.16)
project(cix_squash_installed_host_consumer C)
find_package(PkgConfig REQUIRED)
pkg_check_modules(SQUASH REQUIRED IMPORTED_TARGET squash-0.8)
if(NOT SQUASH_VERSION VERSION_EQUAL "0.8.0")
  message(FATAL_ERROR "This consumer requires the pinned Squash 0.8.0 provider")
endif()
find_package(Threads REQUIRED)
add_executable(cix-squash-host-consumer main.c)
target_compile_features(cix-squash-host-consumer PRIVATE c_std_11)
target_compile_options(cix-squash-host-consumer PRIVATE -Wall -Wextra -Werror)
target_link_libraries(cix-squash-host-consumer PRIVATE PkgConfig::SQUASH Threads::Threads)
# The plugin finds its sibling CIX library through its own $ORIGIN RUNPATH.
# The host executable resolves the selected Squash library through its RUNPATH.
set_target_properties(cix-squash-host-consumer PROPERTIES
  BUILD_RPATH "${SQUASH_LIBRARY_DIRS}" INSTALL_RPATH "${SQUASH_LIBRARY_DIRS}")
