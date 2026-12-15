cmake_minimum_required(VERSION 3.20)
project(tgn_native LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreadedDLL")

set(GODOT_CPP_ROOT "" CACHE PATH "godot-cpp source root")
set(GODOT_CPP_BUILD "" CACHE PATH "godot-cpp build root")
set(ORT_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/third_party/onnxruntime" CACHE PATH "onnxruntime extracted root")

if(NOT EXISTS "${GODOT_CPP_ROOT}/include/godot_cpp/core/class_db.hpp")
    message(FATAL_ERROR "GODOT_CPP_BUILD must point at a configured godot-cpp build")
endif()

add_library(tgn_native SHARED src/tgn_backend.cpp)

target_include_directories(tgn_native PRIVATE
    "${GODOT_CPP_ROOT}/include"
    "${GODOT_CPP_ROOT}/gdextension"
    "${GODOT_CPP_BUILD}/gen/include"
    "${ORT_ROOT}/build/native/include"
)

target_link_libraries(tgn_native PRIVATE
    "${GODOT_CPP_BUILD}/bin/libgodot-cpp.windows.template_release..lib"
    "${ORT_ROOT}/runtimes/win-x64/native/onnxruntime_tgn.lib"
    ws2_32
    advapi32
)

target_compile_definitions(tgn_native PRIVATE TYPED_METHOD_BIND NOMINMAX)

if(MSVC)
    target_compile_options(tgn_native PRIVATE /W3 /O2 /D_CRT_SECURE_NO_WARNINGS)
endif()

set_target_properties(tgn_native PROPERTIES
    PREFIX ""
    OUTPUT_NAME "libtgn_native.windows.template_release.x86_64"
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/bin"
    LIBRARY_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/bin"
)
