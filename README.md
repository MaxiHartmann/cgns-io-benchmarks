# Serial CGNS I/O benchmark

Compare the time and CPU use of reading and writing the same mesh with ADF and
HDF5. CGNS defines how CFD data is organized. ADF and HDF5 are two storage
backends that the CGNS library can use. Both files can have the `.cgns` extension.
The writer selects the backend with `cg_set_file_type`, and the reader asks CGNS
which backend it opened. [CGNS C API](https://cgns.org/standard/MLL/api/c_api.html)

## Build and run

On Linux, use a C++17 compiler, CMake 3.18 or newer, and CGNS development
headers and shared libraries. The build script uses `readelf` and `ldd`, and
the benchmark uses `findmnt` from util-linux. The C++ executable runs on its
own. The runner uses Python 3.11 or newer and its standard library. The plotter also
requires Matplotlib 3.6 or newer. Set `PYTHON` to an absolute interpreter path
for the commands below, such as a work installation or a virtual environment.

```sh
./build.sh
PYTHON=/usr/bin/python3
"$PYTHON" benchmark/run.py --config benchmark/scenarios/serial-baseline.toml
```

The defaults in [build.sh](build.sh) select `/usr/bin/g++`, CGNS under
`/usr/local`, and the system serial HDF5 library. Edit those defaults or override them
when building at work. Use the headers from the selected CGNS installation and
the HDF5 shared library that CGNS was built to use.

```sh
CXX_COMPILER=/opt/gcc/bin/g++ \
CGNS_INCLUDE_DIR=/opt/cgns/include \
CGNS_LIBRARY=/opt/cgns/lib/libcgns.so \
HDF5_LIBRARY=/opt/hdf5/lib/libhdf5.so \
BUILD_DIR="$PWD/build/work" ./build.sh
"$PYTHON" benchmark/run.py --exe build/work/cgns_io --work-dir /path/to/scratch \
    --results-dir benchmark/results/work
```

The script passes the compiler and library paths to CMake explicitly. Use a
separate `BUILD_DIR` when switching compilers. The script checks that CGNS
declares a dependency on the selected HDF5 library's SONAME, then reports and
verifies the files resolved by the Linux loader. Matching SONAMEs alone do
not establish build compatibility, so use a CGNS/HDF5 pair supplied together
by your site. Run the benchmark with the same environment used to build it,
since loader settings such as `LD_LIBRARY_PATH` can change which libraries it uses.

The runner saves measurements and prints medians to stderr. It uses a temporary
directory inside the current directory for generated mesh files and cleans it up on exit. Use
`--work-dir /path/to/scratch` to test an existing directory on another filesystem.
Use `--backend adf` or `--backend hdf5` to run a single backend.

## Define and compare scenarios

Keep one TOML file per experiment you want to repeat. The
[serial baseline](benchmark/scenarios/serial-baseline.toml) runs both storage
backends through a single executable. ADF and HDF5 select how the generated
files are stored. To compare CGNS installations, build each into a separate
directory and give each scenario its own `exe` and `results_dir`. Keep the
workload settings and mount fixed to isolate the library change.

| TOML key | Meaning |
| --- | --- |
| `exe` | Path to the built executable. Defaults to the project's `build/cgns_io`. |
| `results_dir` | Required new directory for the run artifacts. |
| `backend` | `both`, `adf`, or `hdf5` for generated files. Defaults to `both`. |
| `size`, `trials` | Vertices per cube edge and measurements per operation. Defaults to 128 and 5. |
| `work_dir` | Existing mount directory for temporary meshes. Defaults to the current directory. |
| `input` | Existing CGNS file for a read-only run. CGNS detects its backend. |
| `notes` | Optional description of the scenario or environment. |

Relative paths in TOML are resolved from the scenario file's directory.
Command-line flags override TOML values and resolve relative paths from the
current directory. A read-only run uses `input` in place of `backend`, `size`,
and `work_dir`.

For a quick variation, reuse the scenario and give the new run another
results directory.

```sh
"$PYTHON" benchmark/run.py --config benchmark/scenarios/serial-baseline.toml \
    --backend hdf5 --results-dir benchmark/results/hdf5-repeat
```

- `trials.csv` contains one row per measurement. It appears when the run
  finishes successfully. A failed trial can leave `trials.partial.csv`.
- `run.json` records the effective workload and source scenario path, executable
  and SHA-256, host, interpreter, and resolved shared libraries. The
  `build_settings` object records the compiler, compiler version, build type, and
  configured library paths when the executable's build metadata is available.
  The `meshes` array records each file's backend, byte size, coordinate payload,
  and filesystem. Rebuild the executable to also record the CGNS header version
  (CGNS encodes 4.5.0 as 4500), CGNS file version, backend library version
  reported by CGIO, and counts of bases, zones, vertices, and coordinate arrays.
  File inspection runs after the timed reads.
  Add `--notes` to capture details such as the module setup or the build change
  being tested.

```sh
"$PYTHON" benchmark/plot.py benchmark/results/serial-baseline benchmark/results/hdf5-repeat \
    --metric payload_mib_s --output benchmark/results/comparison.png
```

The plot shows medians as bars and individual trials as dots, grouped by read
or write. Use `--metric wall_s`, `--metric cpu_s`, or `--metric cpu_pct` to
compare elapsed time, total CPU seconds, or CPU utilization. Compare runs at
the same payload size when evaluating a library or code change. To compare an
optimized build, point `--exe` at its binary and use the same workload and a
new results directory.

## What goes into a trial

The writer builds a deterministic structured cube with one base, one zone, and
three double-precision coordinate arrays. An edge of 128 gives 2,097,152 total
vertices and 48 MiB of coordinate data. An edge of 256 gives 16,777,216 vertices
and 384 MiB. The writer holds all three arrays in memory. Use the 128 baseline
for quick comparisons under a fixed workload. To test how performance scales,
vary `size` to bracket the coordinate payload of your production meshes. Use
`--input` to measure the coordinate-read workload on a production file with
its actual zone layout and storage backend.

- Every write trial creates a fresh file. The writer prepares the coordinate
  arrays before timing, then measures backend selection, opening, metadata and
  coordinate writes, and closing. File deletion happens outside the timer.
- Read trials reuse the final file for each backend. One unrecorded warm-up read
  precedes the recorded reads. The timer includes opening, reading metadata,
  allocating buffers, reading the coordinates, and closing.
- Each trial starts a fresh process. Process startup and Python overhead are
  outside the timer. The wall clock is monotonic. CPU times come from
  `getrusage(RUSAGE_SELF)`.

| CSV column | Meaning |
| --- | --- |
| `trial` | Trial number within a backend and operation |
| `backend`, `operation` | Storage backend and read or write |
| `payload_bytes` | Bytes in the coordinate arrays as doubles in memory |
| `file_bytes` | File length on disk, including all metadata and arrays |
| `wall_s` | Elapsed seconds |
| `user_s`, `sys_s` | User-mode and kernel-mode CPU seconds |
| `cpu_pct` | `100 × (user_s + sys_s) / wall_s`, with 100% equivalent to one fully occupied core |
| `payload_mib_s` | Coordinate payload in MiB divided by elapsed seconds |
| `fs_type`, `fs_mount`, `fs_source` | Linux filesystem type, mount point, and mount source for the data |

Compare elapsed time, throughput, and CPU seconds together. A lower CPU
percentage can reflect more time waiting. Very short samples can also make
CPU percentages noisy. Reads exercise the operating system's file cache, and
writes can return from `cg_close` while the OS still has dirty pages in memory.
These measurements describe application-visible buffered I/O. Report the mesh
size, CGNS build, and filesystem when comparing runs.

## Compare filesystems

The runner calls `findmnt` before timing. A generated run checks the temporary
directory where it creates the CGNS files. A read-only run checks the resolved
input path, following symlinks. The result directory can be on a different mount.
To compare mounts, repeat the same command with different `--work-dir` paths
while holding the executable, mesh size, backend, and trial count fixed.

## Keep a file and read it again

```sh
./build/cgns_io write hdf5 128 cube.cgns
./build/cgns_io read cube.cgns
"$PYTHON" benchmark/run.py --input cube.cgns --trials 5 \
    --results-dir benchmark/results/cube-reads
```

The writer expects a new output path. The executable prints one line with
the backend, payload bytes, wall seconds, user CPU seconds, and system CPU
seconds. Start with `read_grid` in `cgns_io.cpp` to see the CGNS calls. It
walks bases and zones, reads the core vertices from each zone's primary grid
as doubles, and reuses a single coordinate buffer per zone. The workload covers
coordinates only. Connectivity, boundary conditions, solution arrays, rind
points, and additional grid snapshots are outside its scope.

## Try a CFD example

Download either version of **Constricting channel**, a 12-block structured
mesh, from the CGNS examples page. Decompress the download once and point
`--input` at the resulting file. This exercises the same reader with real mesh
coordinates and multiple zones. Keep the synthetic cube for controlled
comparisons across sizes. [CGNS example files](https://cgns.org/current/examples.html#constricting-channel)

```sh
gzip -dk sqnz_s.hdf.cgns.gz
"$PYTHON" benchmark/run.py --input sqnz_s.hdf.cgns --trials 5 \
    --results-dir benchmark/results/channel-reads
```

## Where MPI fits

This project uses the serial `cg_*` API for both backends. Parallel CGNS uses
the `cgp_*` API and requires MPI, parallel HDF5, and a CGNS build with
parallel support enabled. [Parallel CGNS API](https://cgns.org/standard/MLL/api/c_parallel_api.html)

The filesystem type describes the mount. MPI-IO can work on a local filesystem
such as ext4 for ranks on one machine. Across machines, each rank must be able
to access the same file. A distributed parallel filesystem such as Lustre is
designed to provide shared storage and scale throughput across storage servers.
To establish whether MPI-IO works at a site, test a collective read and write
with its MPI stack on the intended mount and node allocation.
[Open MPI filesystem support](https://docs.open-mpi.org/en/main/tuning-apps/mpi-io.html)
[KIT parallel I/O guide](https://docs.nhr.kit.edu/software/performance/parallel_IO/)

A follow-up experiment could divide the same HDF5
mesh into disjoint coordinate slabs across ranks, then compare one, two, and
four ranks at fixed mesh size. For an MPI benchmark, use the elapsed time of the
slowest rank for throughput and sum CPU seconds across ranks. An MPI runner
would need to launch the ranks and record their count. An OpenMP variant
would need to record its thread count and report process-wide CPU time.
