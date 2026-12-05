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

add_executable(cgns_io cgns_io.cpp)
target_compile_features(cgns_io PRIVATE cxx_std_17)
# Use the selected header even when its directory is an implicit compiler path.
target_compile_definitions(cgns_io PRIVATE
    CGNS_HEADER="${CGNS_INCLUDE_DIR}/cgnslib.h"
    CGIO_HEADER="${CGNS_INCLUDE_DIR}/cgns_io.h")
# Keep HDF5 as a direct runtime dependency so the executable's RUNPATH applies.
target_link_libraries(cgns_io PRIVATE "${CGNS_LIBRARY}"
    "-Wl,--no-as-needed" "${HDF5_LIBRARY}" "-Wl,--as-needed")

file(GENERATE OUTPUT "$<TARGET_FILE_DIR:cgns_io>/cgns_io-build.txt" CONTENT
"compiler=${CMAKE_CXX_COMPILER}
compiler_version=${CMAKE_CXX_COMPILER_ID} ${CMAKE_CXX_COMPILER_VERSION}
build_type=$<CONFIG>
cgns_include_dir=${CGNS_INCLUDE_DIR}
cgns_library=${CGNS_LIBRARY}
hdf5_library=${HDF5_LIBRARY}
openmpi_root=${OPENMPI_ROOT}
")
