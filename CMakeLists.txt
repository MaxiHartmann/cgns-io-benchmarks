cmake_minimum_required(VERSION 3.18)
project(fast_cgns LANGUAGES CXX)

set(CGNS_INCLUDE_DIR "" CACHE PATH "Directory containing cgnslib.h")
set(CGNS_LIBRARY "" CACHE FILEPATH "Absolute path to the CGNS shared library")
set(HDF5_LIBRARY "" CACHE FILEPATH "Absolute path to the HDF5 shared library")
set(OPENMPI_ROOT "" CACHE PATH "Optional Open MPI installation prefix")

if(NOT IS_ABSOLUTE "${CGNS_INCLUDE_DIR}" OR NOT EXISTS "${CGNS_INCLUDE_DIR}/cgnslib.h")
    message(FATAL_ERROR "Set CGNS_INCLUDE_DIR to the absolute directory containing cgnslib.h")
endif()
foreach(library IN ITEMS CGNS_LIBRARY HDF5_LIBRARY)
    if(NOT IS_ABSOLUTE "${${library}}" OR NOT EXISTS "${${library}}")
        message(FATAL_ERROR "Set ${library} to an absolute shared library path")
    endif()
endforeach()
message(STATUS "CGNS: ${CGNS_LIBRARY} (headers: ${CGNS_INCLUDE_DIR})")
message(STATUS "HDF5: ${HDF5_LIBRARY}")

add_library(bench_dependencies INTERFACE)
target_compile_features(bench_dependencies INTERFACE cxx_std_17)
# Use the selected header even when its directory is an implicit compiler path.
target_compile_definitions(bench_dependencies INTERFACE
    CGNS_HEADER="${CGNS_INCLUDE_DIR}/cgnslib.h"
    CGIO_HEADER="${CGNS_INCLUDE_DIR}/cgns_io.h")
# Keep HDF5 as a direct runtime dependency so the executable's RUNPATH applies.
target_link_libraries(bench_dependencies INTERFACE "${CGNS_LIBRARY}"
    "-Wl,--no-as-needed" "${HDF5_LIBRARY}" "-Wl,--as-needed")

add_executable(cgns_io cgns_io.cpp inspect.cpp)
target_link_libraries(cgns_io PRIVATE bench_dependencies)

set(benchmark_targets cgns_io)
find_package(OpenMP QUIET)
if(OpenMP_CXX_FOUND)
    add_executable(cgns_io_omp cgns_io.cpp inspect.cpp)
    target_link_libraries(cgns_io_omp PRIVATE bench_dependencies OpenMP::OpenMP_CXX)
    list(APPEND benchmark_targets cgns_io_omp)
else()
    message(STATUS "cgns_io_omp unavailable: compiler OpenMP support missing")
endif()

option(BENCHMARK_MPI "Build the collective Parallel CGNS executable" OFF)
if(BENCHMARK_MPI)
    if(OPENMPI_ROOT)
        foreach(tool IN ITEMS mpicxx mpiexec)
            if(NOT EXISTS "${OPENMPI_ROOT}/bin/${tool}")
                message(FATAL_ERROR "Missing ${OPENMPI_ROOT}/bin/${tool}")
            endif()
        endforeach()
        set(MPI_CXX_COMPILER "${OPENMPI_ROOT}/bin/mpicxx")
        set(MPIEXEC_EXECUTABLE "${OPENMPI_ROOT}/bin/mpiexec")
    endif()
    find_package(MPI REQUIRED COMPONENTS CXX)
    add_executable(cgns_io_mpi mpi_cube.cpp inspect.cpp)
    target_include_directories(cgns_io_mpi PRIVATE "${CGNS_INCLUDE_DIR}")
    target_link_libraries(cgns_io_mpi PRIVATE bench_dependencies MPI::MPI_CXX)
    list(APPEND benchmark_targets cgns_io_mpi)
endif()

file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/benchmark-targets.txt" "")
foreach(target IN LISTS benchmark_targets)
    file(APPEND "${CMAKE_CURRENT_BINARY_DIR}/benchmark-targets.txt" "${target}\n")
endforeach()

file(GENERATE OUTPUT "$<TARGET_FILE_DIR:cgns_io>/cgns_io-build.txt" CONTENT
"compiler=${CMAKE_CXX_COMPILER}
compiler_version=${CMAKE_CXX_COMPILER_ID} ${CMAKE_CXX_COMPILER_VERSION}
build_type=$<CONFIG>
cgns_include_dir=${CGNS_INCLUDE_DIR}
cgns_library=${CGNS_LIBRARY}
hdf5_library=${HDF5_LIBRARY}
openmpi_root=${OPENMPI_ROOT}
mpi_enabled=${BENCHMARK_MPI}
mpi_compiler=${MPI_CXX_COMPILER}
mpi_launcher=${MPIEXEC_EXECUTABLE}
")
