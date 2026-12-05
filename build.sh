#!/usr/bin/env bash
set -euo pipefail

# Override these paths together to use a matched installation at work.
CGNS_INCLUDE_DIR="${CGNS_INCLUDE_DIR:-/usr/local/include}"
CGNS_LIBRARY="${CGNS_LIBRARY:-/usr/local/lib/libcgns.so}"
HDF5_LIBRARY="${HDF5_LIBRARY:-/usr/lib/x86_64-linux-gnu/hdf5/serial/libhdf5.so}"
CXX_COMPILER="${CXX_COMPILER:-/usr/bin/g++}"
OPENMPI_ROOT="${OPENMPI_ROOT:-}"

project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
build_dir="${BUILD_DIR:-$project_dir/build}"

if [[ -n "$OPENMPI_ROOT" ]]; then
    if [[ "$OPENMPI_ROOT" != /* || ! -x "$OPENMPI_ROOT/bin/mpicxx" ]]; then
        printf 'OPENMPI_ROOT must be an absolute prefix containing bin/mpicxx: %s\n' "$OPENMPI_ROOT" >&2
        exit 1
    fi
    export PATH="$OPENMPI_ROOT/bin:$PATH"
    export CMAKE_PREFIX_PATH="$OPENMPI_ROOT${CMAKE_PREFIX_PATH:+:$CMAKE_PREFIX_PATH}"
    for lib_dir in "$OPENMPI_ROOT/lib64" "$OPENMPI_ROOT/lib"; do
        if [[ -d "$lib_dir" ]]; then
            export LD_LIBRARY_PATH="$lib_dir${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
        fi
    done
fi

if [[ "$CXX_COMPILER" != /* || ! -f "$CXX_COMPILER" || ! -x "$CXX_COMPILER" ]]; then
    printf 'Expected an absolute path to the C++ compiler: %s\n' "$CXX_COMPILER" >&2
    exit 1
fi
if [[ -f "$build_dir/CMakeCache.txt" ]]; then
    cached_compiler="$(sed -n 's/^CMAKE_CXX_COMPILER:[^=]*=//p' "$build_dir/CMakeCache.txt")"
    if [[ -n "$cached_compiler" ]]; then
        if [[ "$(realpath -- "$cached_compiler")" != "$(realpath -- "$CXX_COMPILER")" ]]; then
            printf 'Build directory uses %s. Set BUILD_DIR to a new directory to switch compilers.\n' \
                "$cached_compiler" >&2
            exit 1
        fi
        CXX_COMPILER="$cached_compiler"
    fi
fi

for library in "$CGNS_LIBRARY" "$HDF5_LIBRARY"; do
    if [[ "$library" != /* || ! -f "$library" ]]; then
        printf 'Expected an absolute path to a shared library: %s\n' "$library" >&2
        exit 1
    fi
done

# CGNS already carries its HDF5 ABI dependency. Check it before linking.
hdf5_soname="$(readelf -d "$HDF5_LIBRARY" | awk -F '[][]' '/\(SONAME\)/ {print $2}')"
cgns_dependencies="$(readelf -d "$CGNS_LIBRARY" | awk -F '[][]' '/\(NEEDED\)/ {print $2}')"
if [[ -z "$hdf5_soname" ]] || ! grep -Fxq -- "$hdf5_soname" <<< "$cgns_dependencies"; then
    printf 'CGNS must directly depend on the selected HDF5 shared library SONAME (%s).\n' \
        "${hdf5_soname:-missing}" >&2
    exit 1
fi

cmake -S "$project_dir" -B "$build_dir" -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_CXX_COMPILER:FILEPATH="$CXX_COMPILER" \
    -DCGNS_INCLUDE_DIR:PATH="$CGNS_INCLUDE_DIR" \
    -DCGNS_LIBRARY:FILEPATH="$CGNS_LIBRARY" \
    -DHDF5_LIBRARY:FILEPATH="$HDF5_LIBRARY" \
    -DOPENMPI_ROOT:PATH="$OPENMPI_ROOT"
cmake --build "$build_dir"

# Confirm the runtime loader actually selected both configured files.
dependencies="$(ldd "$build_dir/cgns_io")"
for library in "$CGNS_LIBRARY" "$HDF5_LIBRARY"; do
    soname="$(readelf -d "$library" | awk -F '[][]' '/\(SONAME\)/ {print $2}')"
    resolved="$(awk -v name="$soname" '$1 == name && $2 == "=>" {sub(/^[^=]*=> +/, ""); sub(/ +\(0x[[:xdigit:]]+\)$/, ""); print}' <<< "$dependencies")"
    if [[ -z "$resolved" || "$(realpath -e -- "$resolved")" != "$(realpath -e -- "$library")" ]]; then
        printf 'Runtime library mismatch for %s (loader reports %s).\n' "$library" "${resolved:-missing}" >&2
        exit 1
    fi
    printf 'Runtime library: %s\n' "$resolved"
done
