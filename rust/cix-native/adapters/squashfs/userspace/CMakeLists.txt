cmake_minimum_required(VERSION 3.16)
project(cix_squashfs_userspace C)
if(NOT TARGET cix_squashfs_profile)
  add_subdirectory(../profile profile EXCLUDE_FROM_ALL)
endif()
add_library(cix_sqfs_userspace STATIC cix_sqfs_userspace.c)
target_compile_features(cix_sqfs_userspace PUBLIC c_std_11)
target_include_directories(cix_sqfs_userspace PUBLIC include ../profile/include)
target_link_libraries(cix_sqfs_userspace PUBLIC cix_squashfs_profile)

# Source-specific overlay targets are intentionally not enabled here.  They
# require the pinned third-party checkout stated in README.md.
