# STOCKMIND C++ engine — dependency-free build (g++ -std=c++20).
# A CMakeLists.txt is provided for environments that prefer CMake/ctest.

CXX      ?= g++
CXXFLAGS ?= -std=c++20 -O2 -Wall -Wextra -Iinclude
BUILD    := build

LIB_SRCS := src/json_min.cpp src/config.cpp src/indicators.cpp src/portfolio.cpp \
            src/execution.cpp src/risk.cpp src/strategy.cpp src/inference.cpp src/engine.cpp
LIB_OBJS := $(LIB_SRCS:src/%.cpp=$(BUILD)/%.o)

.PHONY: all test bench clean

all: $(BUILD)/stockmind-engine

HEADERS := $(wildcard include/stockmind/*.hpp)

$(BUILD)/%.o: src/%.cpp $(HEADERS)
	@mkdir -p $(BUILD)
	$(CXX) $(CXXFLAGS) -c $< -o $@

$(BUILD)/stockmind-engine: $(LIB_OBJS) $(BUILD)/main.o
	$(CXX) $(CXXFLAGS) $^ -o $@

$(BUILD)/stockmind-tests: $(LIB_OBJS) tests/test_main.cpp
	@mkdir -p $(BUILD)
	$(CXX) $(CXXFLAGS) $(LIB_OBJS) tests/test_main.cpp -o $@

$(BUILD)/stockmind-bench: $(LIB_OBJS) benchmarks/bench_main.cpp
	@mkdir -p $(BUILD)
	$(CXX) $(CXXFLAGS) $(LIB_OBJS) benchmarks/bench_main.cpp -o $@

test: $(BUILD)/stockmind-tests
	./$(BUILD)/stockmind-tests

bench: $(BUILD)/stockmind-bench
	./$(BUILD)/stockmind-bench

clean:
	rm -rf $(BUILD)
