cmake_minimum_required(VERSION 3.20)
project(EDF41Compatibility VERSION 0.7.0 LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")

add_library(EDF41Compatibility SHARED
  src/compat_entry.cpp
  src/compat_scope_stubs.cpp
  src/edf41missioncmd.cpp
  src/edf41classes.cpp
  src/edf41ai.cpp
  src/edf41fortress.cpp
  src/edf41dragon.cpp
  src/edf41smalldragon.cpp
  src/edf41insects.cpp
  src/edf41mother.cpp
  src/edf41mother401.cpp
  src/edf41robo.cpp
  src/edf41deiroi.cpp
  src/edf41before.cpp
  src/edf41sound.cpp
  src/edf41net.cpp
  common/memory.cpp
  common/patch.cpp
)
target_include_directories(EDF41Compatibility PRIVATE src common include)
target_compile_definitions(EDF41Compatibility PRIVATE EDF41_COMPAT_MISSION_ONLY=1)
if(MSVC)
  target_compile_options(EDF41Compatibility PRIVATE /O2 /W4 /utf-8 /permissive- /Gy /Gw)
  target_link_options(EDF41Compatibility PRIVATE /OPT:REF /OPT:ICF)
endif()
target_link_libraries(EDF41Compatibility PRIVATE user32)
set_target_properties(EDF41Compatibility PROPERTIES OUTPUT_NAME "EDF41Compatibility")

option(EDF41_HECTOR_PLAYTEST "Enable Hector hit response and bounded shot tracing at startup" OFF)
if(EDF41_HECTOR_PLAYTEST)
  target_compile_definitions(EDF41Compatibility PRIVATE EDF41_HECTOR_PLAYTEST=1)
endif()

option(EDF41_HECTOR_ENTITY_PILOT "Build standalone Hector logic without engine registration" OFF)
if(EDF41_HECTOR_ENTITY_PILOT)
  add_executable(HectorEntityPilot tests/hector_entity_test.cpp)
  target_include_directories(HectorEntityPilot PRIVATE src)
  if(MSVC)
    target_compile_options(HectorEntityPilot PRIVATE /utf-8 /W4)
  endif()
endif()

option(EDF41_INDEPENDENT_SDK "Build independent SDK and mission lifecycle tests" OFF)
if(EDF41_INDEPENDENT_SDK)
  enable_testing()
  add_subdirectory(independent_sdk)
endif()
