add_library(IndependentEntitySDK INTERFACE)
target_include_directories(IndependentEntitySDK INTERFACE "${CMAKE_CURRENT_SOURCE_DIR}" "${CMAKE_CURRENT_SOURCE_DIR}/../src")
target_compile_features(IndependentEntitySDK INTERFACE cxx_std_17)
foreach(name IN ITEMS lifecycle mission lease)
  add_executable(SDK_${name} ${name}_test.cpp)
  target_link_libraries(SDK_${name} PRIVATE IndependentEntitySDK)
  if(MSVC)
    target_compile_options(SDK_${name} PRIVATE /W4 /WX /utf-8 /permissive-)
  endif()
  add_test(NAME SDK_${name} COMMAND SDK_${name})
endforeach()


