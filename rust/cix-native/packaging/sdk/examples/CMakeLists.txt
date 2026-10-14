cmake_minimum_required(VERSION 3.21)
project(CIXNativeCapabilitiesExample LANGUAGES CXX)

# Use an SDK with the capability header and matching newly built library.
# An old package with the same package-version string may lack the query symbol.
find_package(CIX CONFIG REQUIRED)
add_executable(cix_native_buffer_capabilities native_buffer_capabilities.cpp)
target_compile_features(cix_native_buffer_capabilities PRIVATE cxx_std_17)
target_link_libraries(cix_native_buffer_capabilities PRIVATE CIX::native)
