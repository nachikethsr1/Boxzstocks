cmake_minimum_required(VERSION 3.20)
project(stockmind-engine LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()

option(STOCKMIND_WITH_ONNXRUNTIME
  "Build the in-process ONNX Runtime prediction provider (requires the ONNX Runtime C++ SDK)"
  OFF)
option(STOCKMIND_BUILD_TESTS "Build unit tests" ON)
option(STOCKMIND_BUILD_BENCH "Build benchmarks" OFF)

add_library(stockmind-engine-lib
  src/json_min.cpp
  src/config.cpp
  src/indicators.cpp
  src/portfolio.cpp
  src/execution.cpp
  src/risk.cpp
  src/strategy.cpp
  src/inference.cpp
  src/engine.cpp)
target_include_directories(stockmind-engine-lib PUBLIC include)
target_compile_options(stockmind-engine-lib PRIVATE -Wall -Wextra)

add_executable(stockmind-engine src/main.cpp)
target_link_libraries(stockmind-engine PRIVATE stockmind-engine-lib)

if(STOCKMIND_WITH_ONNXRUNTIME)
  # The ONNX graph exported by intelligence/inference/export_onnx.py matches
  # IPredictionProvider (see include/stockmind/inference.hpp). Linking the
  # SDK is intentionally explicit: find the package in the environment.
  find_package(onnxruntime REQUIRED)
  target_compile_definitions(stockmind-engine-lib PUBLIC STOCKMIND_WITH_ONNXRUNTIME=1)
  target_link_libraries(stockmind-engine-lib PUBLIC onnxruntime::onnxruntime)
  message(STATUS "ONNX Runtime provider enabled")
else()
  message(STATUS "ONNX Runtime provider disabled (JSON prediction bundles used)")
endif()

if(STOCKMIND_BUILD_TESTS)
  enable_testing()
  add_executable(stockmind-tests tests/test_main.cpp)
  target_link_libraries(stockmind-tests PRIVATE stockmind-engine-lib)
  add_test(NAME stockmind-engine-tests COMMAND stockmind-tests)
endif()

if(STOCKMIND_BUILD_BENCH)
  add_executable(stockmind-bench benchmarks/bench_main.cpp)
  target_link_libraries(stockmind-bench PRIVATE stockmind-engine-lib)
endif()
