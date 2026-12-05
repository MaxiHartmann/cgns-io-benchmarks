# CGNS I/O benchmarks

Benchmark CGNS coordinate I/O. Requires Linux, a C++17 compiler,
CMake 3.18+, compatible CGNS and HDF5 development libraries, and Python 3.11+.
Plotting requires Matplotlib 3.6+.

```sh
./build.sh
python3 benchmark/run.py --config benchmark/scenarios/serial-baseline.toml --keep-meshes
python3 benchmark/plot.py benchmark/results/serial-baseline \
    --metric wall_s --metric payload_mib_s --metric cpu_s \
    --output benchmark/results/serial-baseline/comparison.png
```

## Builds

Override `CXX_COMPILER`, `CGNS_INCLUDE_DIR`, `CGNS_LIBRARY`, and `HDF5_LIBRARY`
with absolute paths to use a different installation. Set `BUILD_DIR` to a
separate directory for each build and select it with `--exe` or the TOML `exe` key.

Set `OPENMPI_ROOT=/path/to/openmpi` to expose a custom Open MPI installation
to the build. Use the same library environment when running the executable.
`./build.sh` lists each built executable. It enables the MPI target when the selected
CGNS and HDF5 libraries provide parallel I/O. Use `BENCHMARK_MPI=ON` to require
MPI or `OFF` for a serial-library build. The serial target is `cgns_io`. With OpenMP available, the build also produces
`cgns_io_omp`. Threads fill independent Z planes in memory, then one thread
writes the cube. Compare `end_to_end_s` for preparation plus I/O and process
startup. The `wall_s` column measures the I/O operation alone.

```sh
OMP_NUM_THREADS=4 python3 benchmark/run.py --exe build/cgns_io_omp \
    --backend hdf5 --results-dir benchmark/results/omp4
```

Build HDF5 with parallel I/O enabled using your Open MPI installation. Build
CGNS with parallel support against that HDF5 and the same MPI installation.
Point the benchmark at the installed prefixes (example paths below). The
script searches `lib` and `lib64`. Explicit library paths take precedence.
The runner uses the MPI launcher recorded at build time.

```sh
OPENMPI_ROOT=/opt/openmpi HDF5_ROOT=/opt/hdf5-mpi CGNS_ROOT=/opt/cgns-mpi \
    BUILD_DIR="$PWD/build/parallel" BENCHMARK_MPI=ON ./build.sh
python3 benchmark/run.py --exe build/parallel/cgns_io_mpi --mpi-ranks 2 \
    --backend hdf5 --size 128 --results-dir benchmark/results/mpi2
```

Each MPI rank is a separate process. Ranks collectively read or write disjoint
Z slabs of one HDF5 cube. The runner reports the maximum rank wall time and
summed CPU time. MPI reads support the generated cube layout.

## Scenarios and results

The [baseline TOML](benchmark/scenarios/serial-baseline.toml) runs both backends
with five trials. `size` is vertices per cube edge. A size of 128 gives 48 MiB
of coordinate data, and 256 gives 384 MiB. Use `--work-dir` to select the
filesystem under test, or `--input FILE` to read coordinates from an existing
CGNS file. TOML paths are relative to the scenario. Command-line overrides
are relative to the current directory. Each run needs a new results directory.

The runner records the data filesystem's type, mount point, and source in
both result files. For comparisons, hold the mesh and mount fixed. A
multi-node MPI run requires every rank to access the same file on shared
storage. A single-node MPI run can use a local filesystem.

- `trials.csv` contains per-trial wall time, CPU time, and payload throughput.
- `run.json` records the effective configuration, executable and libraries,
  build settings, and file metadata.
- `adf.cgns` and/or `hdf5.cgns` are saved in the results directory with
  `--keep-meshes` or `keep_meshes = true` in TOML. Each is the final timed
  write for its backend. Generated files are temporary by default.

Writes create fresh files and exclude coordinate generation. Reads include
one untimed warm-up. These are buffered coordinate-I/O measurements. They
exclude connectivity and solution arrays. Plot bars show medians and dots
show individual trials.

Git tracks the source and scenarios. The default `build/` and
`benchmark/results/` directories are ignored.
