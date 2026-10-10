# Authored fixture only: requires a NEW explicit root, never an existing SDK.
if(NOT DEFINED CIX_TEST_ROOT OR EXISTS "${CIX_TEST_ROOT}" OR IS_SYMLINK "${CIX_TEST_ROOT}")
    message(FATAL_ERROR "Uninstall fixture requires an absent explicit test root")
endif()
cmake_path(IS_ABSOLUTE CIX_TEST_ROOT _absolute)
if(NOT _absolute OR CIX_TEST_ROOT STREQUAL "/")
    message(FATAL_ERROR "Uninstall fixture requires a non-root absolute test root")
endif()
set(_scripts "${CMAKE_CURRENT_LIST_DIR}/../cmake")
file(MAKE_DIRECTORY "${CIX_TEST_ROOT}")
function(prepare name)
    set(_root "${CIX_TEST_ROOT}/${name}")
    set(_prefix "${_root}/prefix")
    file(MAKE_DIRECTORY "${_prefix}/include")
    file(WRITE "${_prefix}/include/owned-a" "owned A")
    file(WRITE "${_prefix}/include/owned-b" "owned B")
    file(WRITE "${_prefix}/include/unrelated" "KEEP")
    file(WRITE "${_root}/outside" "FOREIGN KEEP")
    file(WRITE "${_root}/manifest.txt" "${_prefix}/include/owned-a\n${_prefix}/include/owned-b\n")
    execute_process(COMMAND "${CMAKE_COMMAND}"
        "-DCMAKE_INSTALL_PREFIX=${_prefix}"
        "-DCMAKE_INSTALL_MANIFEST_FILES=${_prefix}/include/owned-a;${_prefix}/include/owned-b"
        "-DCIX_RECEIPT=${_root}/receipt.json"
        -P "${_scripts}/RecordOwnedFiles.cmake"
        RESULT_VARIABLE _result)
    if(NOT _result STREQUAL "0")
        message(FATAL_ERROR "Fixture ownership recording failed: ${name}")
    endif()
    set(ROOT "${_root}" PARENT_SCOPE)
    set(PREFIX "${_prefix}" PARENT_SCOPE)
endfunction()
function(invoke remove expected)
    execute_process(COMMAND "${CMAKE_COMMAND}"
        "-DCIX_PREFIX=${PREFIX}" "-DCIX_RECEIPT=${ROOT}/receipt.json"
        "-DCIX_MANIFEST=${ROOT}/manifest.txt" "-DCIX_REMOVE=${remove}"
        -P "${_scripts}/UninstallOwnedFiles.cmake"
        RESULT_VARIABLE _result OUTPUT_VARIABLE _out ERROR_VARIABLE _err)
    file(WRITE "${ROOT}/last-command.log" "${_out}\n${_err}")
    if(expected STREQUAL "PASS" AND NOT _result STREQUAL "0")
        message(FATAL_ERROR "Expected success: ${_err}")
    elseif(expected STREQUAL "FAIL" AND _result STREQUAL "0")
        message(FATAL_ERROR "Expected safe refusal")
    endif()
endfunction()
function(kept)
    if(NOT EXISTS "${PREFIX}/include/owned-a" OR NOT EXISTS "${PREFIX}/include/owned-b" OR
       NOT EXISTS "${PREFIX}/include/unrelated" OR NOT EXISTS "${ROOT}/outside")
        message(FATAL_ERROR "Safe refusal removed a retained file")
    endif()
endfunction()

prepare(positive)
invoke(ON FAIL) # Removal requires an earlier successful plan.
kept()
invoke(OFF PASS)
kept()
invoke(ON PASS)
if(EXISTS "${PREFIX}/include/owned-a" OR EXISTS "${PREFIX}/include/owned-b" OR
   NOT EXISTS "${PREFIX}/include/unrelated" OR NOT IS_DIRECTORY "${PREFIX}/include" OR
   NOT EXISTS "${ROOT}/outside")
    message(FATAL_ERROR "Owned-only uninstall failed or removed an unrelated file/directory")
endif()

prepare(changed_hash)
invoke(OFF PASS)
file(WRITE "${PREFIX}/include/owned-a" "USER MODIFIED")
invoke(ON FAIL)
kept()

prepare(missing)
invoke(OFF PASS)
file(REMOVE "${PREFIX}/include/owned-a") # Disposable fixture action only.
invoke(ON FAIL)
if(NOT EXISTS "${PREFIX}/include/owned-b" OR NOT EXISTS "${PREFIX}/include/unrelated")
    message(FATAL_ERROR "Missing-file refusal removed another file")
endif()

prepare(foreign_manifest)
file(APPEND "${ROOT}/manifest.txt" "${ROOT}/outside\n")
invoke(OFF FAIL)
kept()

prepare(outside_registry)
file(READ "${ROOT}/receipt.json" _registry)
string(JSON _registry SET "${_registry}" files 0 path "\"../outside\"")
file(WRITE "${ROOT}/receipt.json" "${_registry}")
file(WRITE "${ROOT}/manifest.txt" "${ROOT}/outside\n${PREFIX}/include/owned-b\n")
invoke(OFF FAIL)
kept()

prepare(symlink_parent)
file(RENAME "${PREFIX}/include" "${ROOT}/saved-include")
file(CREATE_LINK "${ROOT}/saved-include" "${PREFIX}/include" SYMBOLIC RESULT _result)
if(NOT _result STREQUAL "0")
    message(FATAL_ERROR "Symlink refusal fixture unavailable")
endif()
invoke(OFF FAIL)
kept()

prepare(plan_changed)
invoke(OFF PASS)
file(APPEND "${ROOT}/manifest.txt" "\n")
invoke(ON FAIL)
kept()

# CMake's install manifest retains logical paths without DESTDIR. The registry
# must hash staged files and apply without depending on a later environment.
function(prepare_staged name)
    set(_root "${CIX_TEST_ROOT}/${name}")
    set(_stage "${_root}/stage")
    set(_logical "/sdk-owned-fixture")
    set(_prefix "${_stage}${_logical}")
    file(MAKE_DIRECTORY "${_prefix}/include")
    file(WRITE "${_prefix}/include/owned-a" "owned A")
    file(WRITE "${_prefix}/include/owned-b" "owned B")
    file(WRITE "${_prefix}/include/unrelated" "KEEP")
    file(WRITE "${_root}/outside" "FOREIGN KEEP")
    file(WRITE "${_root}/manifest.txt" "${_logical}/include/owned-a\n${_logical}/include/owned-b\n")
    execute_process(COMMAND "${CMAKE_COMMAND}" -E env "DESTDIR=${_stage}"
        "${CMAKE_COMMAND}" "-DCMAKE_INSTALL_PREFIX=${_logical}"
        "-DCMAKE_INSTALL_MANIFEST_FILES=${_logical}/include/owned-a;${_logical}/include/owned-b"
        "-DCIX_RECEIPT=${_root}/receipt.json"
        -P "${_scripts}/RecordOwnedFiles.cmake" RESULT_VARIABLE _result)
    if(NOT _result STREQUAL "0")
        message(FATAL_ERROR "DESTDIR ownership recording failed")
    endif()
    file(READ "${_root}/receipt.json" _registry)
    string(JSON _recorded_prefix GET "${_registry}" prefix)
    string(JSON _manifest_prefix GET "${_registry}" manifest_prefix)
    string(JSON _destdir GET "${_registry}" destdir)
    if(NOT _recorded_prefix STREQUAL _prefix OR NOT _manifest_prefix STREQUAL _logical OR
       NOT _destdir STREQUAL _stage)
        message(FATAL_ERROR "DESTDIR registry prefix mapping differs")
    endif()
    set(ROOT "${_root}" PARENT_SCOPE)
    set(PREFIX "${_prefix}" PARENT_SCOPE)
endfunction()

prepare_staged(destdir_positive)
invoke(OFF PASS)
kept()
invoke(ON PASS)
if(EXISTS "${PREFIX}/include/owned-a" OR EXISTS "${PREFIX}/include/owned-b" OR
   NOT EXISTS "${PREFIX}/include/unrelated" OR NOT EXISTS "${ROOT}/outside")
    message(FATAL_ERROR "DESTDIR owned-only removal failed")
endif()

prepare_staged(destdir_replaced)
invoke(OFF PASS)
file(WRITE "${PREFIX}/include/owned-a" "USER MODIFIED STAGED FILE")
invoke(ON FAIL)
kept()

prepare_staged(destdir_outside)
file(READ "${ROOT}/receipt.json" _registry)
string(JSON _registry SET "${_registry}" files 0 path "\"../outside\"")
file(WRITE "${ROOT}/receipt.json" "${_registry}")
invoke(OFF FAIL)
kept()

prepare_staged(destdir_symlink)
file(RENAME "${PREFIX}/include" "${ROOT}/saved-include")
file(CREATE_LINK "${ROOT}/saved-include" "${PREFIX}/include" SYMBOLIC RESULT _result)
if(NOT _result STREQUAL "0")
    message(FATAL_ERROR "DESTDIR symlink fixture unavailable")
endif()
invoke(OFF FAIL)
kept()
message(STATUS "SDK owned uninstall authored fixture cases passed")
