# CGNS I/O benchmarks

Compare serial ADF and HDF5 coordinate I/O. Requires Linux, a C++17 compiler,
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
The benchmark uses serial CGNS calls. Shared-file parallel I/O would require
the MPI-enabled CGNS and HDF5 libraries and the CGNS `cgp_*` API. OpenMP is
provided by the compiler and is not used by this benchmark.

## Scenarios and results

The [baseline TOML](benchmark/scenarios/serial-baseline.toml) runs both backends
with five trials. `size` is vertices per cube edge. A size of 128 gives 48 MiB
of coordinate data, and 256 gives 384 MiB. Use `--work-dir` to select the
filesystem under test, or `--input FILE` to read coordinates from an existing
CGNS file. TOML paths are relative to the scenario. Command-line overrides
are relative to the current directory. Each run needs a new results directory.

The runner records the data filesystem's type, mount point, and source in
both result files. For comparisons, hold the mesh and mount fixed. A future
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
