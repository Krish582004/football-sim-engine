cmake_minimum_required(VERSION 3.20)
project(VectorPitchCore2027 LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_executable(vectorpitch_core src/main.cpp)
target_include_directories(vectorpitch_core PRIVATE include)
