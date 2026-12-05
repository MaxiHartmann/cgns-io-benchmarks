#!/usr/bin/env bash
set -euo pipefail

# Exact header/library overrides take precedence over installation prefixes.
prefix_library() {
    local prefix=$1 name=$2 candidate
    for candidate in "$prefix/lib/$name" "$prefix/lib64/$name"; do
        if [[ -f "$candidate" ]]; then
            printf '%s\n' "$candidate"
            return
        fi
    done
    printf 'Cannot find %s under %s/{lib,lib64}. Set the library path explicitly.\n' "$name" "$prefix" >&2
    return 1
}

CGNS_INCLUDE_DIR="${CGNS_INCLUDE_DIR:-${CGNS_ROOT:-/usr/local}/include}"
if [[ -z "${CGNS_LIBRARY:-}" && -n "${CGNS_ROOT:-}" ]]; then
    CGNS_LIBRARY="$(prefix_library "$CGNS_ROOT" libcgns.so)"
fi
if [[ -z "${HDF5_LIBRARY:-}" && -n "${HDF5_ROOT:-}" ]]; then
    HDF5_LIBRARY="$(prefix_library "$HDF5_ROOT" libhdf5.so)"
fi
CGNS_LIBRARY="${CGNS_LIBRARY:-/usr/local/lib/libcgns.so}"
HDF5_LIBRARY="${HDF5_LIBRARY:-/usr/lib/x86_64-linux-gnu/hdf5/serial/libhdf5.so}"
CXX_COMPILER="${CXX_COMPILER:-/usr/bin/g++}"
OPENMPI_ROOT="${OPENMPI_ROOT:-}"
BENCHMARK_MPI="${BENCHMARK_MPI:-AUTO}"
case "${BENCHMARK_MPI^^}" in
    AUTO) BENCHMARK_MPI=AUTO ;;
    ON|TRUE|YES|1) BENCHMARK_MPI=ON ;;
    OFF|FALSE|NO|0) BENCHMARK_MPI=OFF ;;
    *) printf 'Expected BENCHMARK_MPI=AUTO, ON, or OFF\n' >&2; exit 1 ;;
esac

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

if [[ "$BENCHMARK_MPI" != OFF ]]; then
    missing=""
    for entry in "$HDF5_LIBRARY:H5Pset_fapl_mpio" "$CGNS_LIBRARY:cgp_open"; do
        library="${entry%:*}"
        symbol="${entry##*:}"
        if ! nm -D --defined-only "$library" | awk -v sym="$symbol" \
            '{split($NF, field, "@"); if (field[1] == sym) found=1} END {exit !found}'; then
            missing="$library lacks $symbol"
            break
        fi
    done
    if [[ -z "$missing" && ! -f "$CGNS_INCLUDE_DIR/pcgnslib.h" ]]; then
        missing="missing $CGNS_INCLUDE_DIR/pcgnslib.h"
    fi
    if [[ -z "$missing" ]]; then
        BENCHMARK_MPI=ON
    else
        printf 'cgns_io_mpi unavailable: %s\n' "$missing" >&2
        if [[ "$BENCHMARK_MPI" == ON ]]; then exit 1; fi
        BENCHMARK_MPI=OFF
    fi
fi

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
    -DBENCHMARK_MPI:BOOL="$BENCHMARK_MPI" \
    -DOPENMPI_ROOT:PATH="$OPENMPI_ROOT"
mapfile -t targets < "$build_dir/benchmark-targets.txt"
cmake --build "$build_dir" --target "${targets[@]}"

for target in "${targets[@]}"; do
    dependencies="$(ldd "$build_dir/$target")"
    for library in "$CGNS_LIBRARY" "$HDF5_LIBRARY"; do
        soname="$(readelf -d "$library" | awk -F '[][]' '/\(SONAME\)/ {print $2}')"
        resolved="$(awk -v name="$soname" '$1 == name && $2 == "=>" {sub(/^[^=]*=> +/, ""); sub(/ +\(0x[[:xdigit:]]+\)$/, ""); print}' <<< "$dependencies")"
        if [[ -z "$resolved" || "$(realpath -e -- "$resolved")" != "$(realpath -e -- "$library")" ]]; then
            printf 'Runtime library mismatch for %s (loader reports %s).\n' "$library" "${resolved:-missing}" >&2
            exit 1
        fi
    done
    printf 'Built and verified %s\n' "$build_dir/$target"
done

if [[ "$BENCHMARK_MPI" == ON && -n "$OPENMPI_ROOT" ]]; then
    dependencies="$(ldd "$build_dir/cgns_io_mpi")"
    resolved_mpi="$(awk '$1 ~ /^libmpi\.so/ && $2 == "=>" {print $3; exit}' <<< "$dependencies")"
    mpi_libdirs="$("$OPENMPI_ROOT/bin/mpicxx" --showme:libdirs)"
    read -r -a directories <<< "$mpi_libdirs"
    for directory in "${directories[@]}"; do
        if [[ "$directory/libmpi.so" -ef "$resolved_mpi" ]]; then
            printf 'Runtime MPI library: %s\n' "$resolved_mpi"
            exit 0
        fi
    done
    printf 'MPI library mismatch: %s resolved outside wrapper library directories (%s).\n' \
        "${resolved_mpi:-missing}" "$mpi_libdirs" >&2
    exit 1
fi
