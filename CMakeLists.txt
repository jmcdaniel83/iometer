# Cross-platform build for Dynamo (Iometer's load generator) and the bridge's
# layout generator. Replaces src/Makefile-Linux.* and src/msvs11/Dynamo.vcxproj
# for Dynamo; the old files are kept for now.
#
#   cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
#   cmake --build build --config Release
#
# Outputs land in build/bin (build/bin/Release with Visual Studio generators).
# The old MFC GUI (Iometer.exe) is not built here; it stays on src/msvs11.

cmake_minimum_required(VERSION 3.16)
project(iometer VERSION 1.1.0 LANGUAGES CXX)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/bin)

set(SRC ${CMAKE_CURRENT_SOURCE_DIR}/src)

# ---------------------------------------------------------------------------
# Platform settings shared by Dynamo and the layout generator. Keeping them in
# one place matters: the bridge's layout JSON is only right if layout.cpp sees
# exactly the same defines as the Dynamo it talks to.
# ---------------------------------------------------------------------------
add_library(iometer_platform INTERFACE)
target_include_directories(iometer_platform INTERFACE ${SRC})
target_compile_definitions(iometer_platform INTERFACE
  USE_NEW_DISCOVERY_MECHANISM
  FORCE_STRUCT_ALIGN
  IOMTR_SETTING_CPU_AFFINITY
)

if(CMAKE_SIZEOF_VOID_P EQUAL 8)
  set(IOMTR_64 ON)
endif()

if(WIN32)
  if(IOMTR_64)
    target_compile_definitions(iometer_platform INTERFACE IOMTR_OS_WIN64 IOMTR_CPU_X86_64)
  else()
    target_compile_definitions(iometer_platform INTERFACE IOMTR_OS_WIN32 IOMTR_CPU_I386)
  endif()
  target_compile_definitions(iometer_platform INTERFACE
    IOMTR_OSFAMILY_WINDOWS
    _PULSAR_
    _CONSOLE
    # Minimum Windows version: Windows 7 (was WINVER=0x0502, XP / Server 2003).
    # Set only _WIN32_WINNT; SDKDDKVer.h (via src/targetver.h) derives WINVER
    # from it. Setting both separately made MFC define some structs twice.
    _WIN32_WINNT=0x0601
    NOMINMAX
    _CRT_SECURE_NO_WARNINGS
    _CRT_SECURE_NO_DEPRECATE
    _WINSOCK_DEPRECATED_NO_WARNINGS
  )
elseif(CMAKE_SYSTEM_NAME STREQUAL "Linux")
  if(CMAKE_SYSTEM_PROCESSOR MATCHES "x86_64|AMD64")
    target_compile_definitions(iometer_platform INTERFACE IOMTR_CPU_X86_64 IOMTR_SETTING_GCC_M64)
  elseif(CMAKE_SYSTEM_PROCESSOR MATCHES "i.86")
    target_compile_definitions(iometer_platform INTERFACE IOMTR_CPU_I386)
  else()
    message(FATAL_ERROR "Linux on ${CMAKE_SYSTEM_PROCESSOR} isn't wired into CMake yet; "
                        "see src/Makefile-Linux.* for the old per-CPU settings.")
  endif()
  target_compile_definitions(iometer_platform INTERFACE
    IOMTR_OSFAMILY_UNIX
    IOMTR_OS_LINUX
    _GNU_SOURCE
    _LARGEFILE_SOURCE
    _LARGEFILE64_SOURCE
    _FILE_OFFSET_BITS=64
    _REENTRANT
    NOMINMAX
    IOMTR_SETTING_LINUX_LIBAIO
  )
else()
  message(FATAL_ERROR "${CMAKE_SYSTEM_NAME} isn't wired into CMake yet (Linux and Windows are).")
endif()

# ---------------------------------------------------------------------------
# Dynamo
# ---------------------------------------------------------------------------
set(DYNAMO_COMMON_SOURCES
  ByteOrder.cpp
  IOAccess.cpp
  IOCompletionQ.cpp
  IOCQAIO.cpp
  IOGlobals.cpp
  IOGrunt.cpp
  IOManager.cpp
  IOPort.cpp
  IOPortTCP.cpp
  IOTarget.cpp
  IOTargetDisk.cpp
  IOTargetTCP.cpp
  IOTime.cpp
  NetTCP.cpp
  Network.cpp
  Pulsar.cpp
)

if(WIN32)
  set(DYNAMO_PLATFORM_SOURCES
    IOManagerWin.cpp
    IOPerformance.cpp
    # Virtual Interface Architecture (VI) network targets, Windows only.
    IOCQVI.cpp
    IOTargetVI.cpp
    IOVIPL.cpp
    NetVI.cpp
    VINic.cpp
  )
else()
  set(DYNAMO_PLATFORM_SOURCES
    IOManagerLinux.cpp
    IOPerformanceLinux.cpp
  )
endif()

list(TRANSFORM DYNAMO_COMMON_SOURCES PREPEND ${SRC}/)
list(TRANSFORM DYNAMO_PLATFORM_SOURCES PREPEND ${SRC}/)

add_executable(dynamo ${DYNAMO_COMMON_SOURCES} ${DYNAMO_PLATFORM_SOURCES})
target_link_libraries(dynamo PRIVATE iometer_platform)

if(WIN32)
  target_link_libraries(dynamo PRIVATE ws2_32 mswsock version netapi32)
  if(MSVC)
    # Static C runtime, like the old project: Dynamo.exe runs on a fresh machine
    # without installing the Visual C++ redistributable.
    set_property(TARGET dynamo PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
    target_compile_options(dynamo PRIVATE /W3)
    option(DYNAMO_REQUIRE_ADMIN "Ask Windows for administrator rights when Dynamo starts (needed for raw disks)" ON)
    if(DYNAMO_REQUIRE_ADMIN)
      target_link_options(dynamo PRIVATE "/MANIFESTUAC:level='requireAdministrator' uiAccess='false'")
    endif()
  endif()
else()
  find_library(AIO_LIBRARY aio)
  if(NOT AIO_LIBRARY)
    message(FATAL_ERROR "libaio not found. Install it first, e.g. sudo apt install libaio-dev")
  endif()
  find_package(Threads REQUIRED)
  target_link_libraries(dynamo PRIVATE ${AIO_LIBRARY} Threads::Threads rt)
  # -fno-strict-aliasing: src/IOCommon.h type-puns pointers. The old makefile
  # built at -O, where that is harmless; -O2/-O3 may miscompile it.
  target_compile_options(dynamo PRIVATE -Wall -fno-strict-aliasing)
endif()

# ---------------------------------------------------------------------------
# Layout generator for the Python bridge (bridge/layout.cpp)
# ---------------------------------------------------------------------------
add_executable(iometer-layout ${CMAKE_CURRENT_SOURCE_DIR}/bridge/layout.cpp)
target_link_libraries(iometer-layout PRIVATE iometer_platform)
if(MSVC)
  set_property(TARGET iometer-layout PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
endif()
