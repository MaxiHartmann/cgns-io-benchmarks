#!/usr/bin/env python3
"""Run serial CGNS trials and save a named benchmark result directory."""

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import tomllib

PROJECT_DIR = Path(__file__).resolve().parents[1]


def positive(text):
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def filesystem_info(path):
    output = subprocess.check_output(
        ["findmnt", "--json", "--list", "--first-only", "--target", str(path),
         "--output", "FSTYPE,TARGET,SOURCE"],
        text=True,
    )
    mount, = json.loads(output)["filesystems"]
    info = {
        "fs_type": mount["fstype"],
        "fs_mount": mount["target"],
        "fs_source": mount["source"],
    }
    print(
        f"Filesystem for {path}: {info['fs_type']} on {info['fs_mount']} "
        f"({info['fs_source']})",
        file=sys.stderr,
    )
    return info


def run_trial(args, operation, path, *arguments):
    if args.mpi_ranks:
        command = [args.mpi_launcher, "-n", str(args.mpi_ranks), str(args.exe), operation, str(args.size)]
    else:
        command = [str(args.exe), operation, *map(str, arguments)]
    start = time.perf_counter()
    output = subprocess.check_output([*command, str(path)], text=True)
    total = time.perf_counter() - start
    backend, payload, wall, user, system = output.strip().split(",")
    wall, user, system = map(float, (wall, user, system))
    mib = int(payload) / 2**20
    return {
        "backend": backend,
        "operation": operation,
        "payload_bytes": int(payload),
        "file_bytes": path.stat().st_size,
        "wall_s": wall,
        "end_to_end_s": total,
        "user_s": user,
        "sys_s": system,
        "cpu_pct": 100 * (user + system) / wall,
        "payload_mib_s": mib / wall,
    }


def report(writer, rows, filesystem):
    for trial, row in enumerate(rows, start=1):
        writer.writerow({"trial": trial, **row, **filesystem})
    print(
        f"{rows[0]['backend']} {rows[0]['operation']}  "
        f"median {statistics.median(r['wall_s'] for r in rows):.4g} s, "
        f"{statistics.median(r['payload_mib_s'] for r in rows):.4g} MiB/s, "
        f"{statistics.median(r['cpu_pct'] for r in rows):.3g}% CPU",
        file=sys.stderr,
    )


def describe_mesh(executable, path, sample, filesystem):
    mesh = {
        "filename": path.name,
        "backend": sample["backend"],
        "file_bytes": sample["file_bytes"],
        "coordinate_payload_bytes": sample["payload_bytes"],
        **filesystem,
    }
    inspection = subprocess.run(
        [str(executable), "inspect", str(path)], capture_output=True, text=True
    )
    if inspection.returncode:
        # Older benchmark binaries support only the original read/write commands.
        if "Usage: cgns_io read FILE | cgns_io write" not in inspection.stderr:
            raise ValueError(inspection.stderr.strip() or "CGNS file inspection failed")
        return mesh
    details = dict(line.split("=", 1) for line in inspection.stdout.splitlines())
    mesh.update({
        "cgns_header_version": int(details["cgns_header_version"]),
        "cgns_file_version": float(details["cgns_file_version"]),
        "backend_library_version": details["backend_library_version"] or None,
        **{key: int(details[key]) for key in ("bases", "zones", "vertices", "coordinate_arrays")},
    })
    return mesh


def run_benchmark(args, writer, save_mesh):
    executable = args.exe

    def read_trials(path, filesystem):
        run_trial(args, "read", path)  # Warm up the filesystem cache.
        rows = [run_trial(args, "read", path) for _ in range(args.trials)]
        report(writer, rows, filesystem)
        return describe_mesh(executable, path, rows[-1], filesystem)

    if args.input is not None:
        save_mesh(read_trials(args.input, filesystem_info(args.input)))
        return

    backends = ("adf", "hdf5") if args.backend == "both" else (args.backend,)
    with tempfile.TemporaryDirectory(prefix="cgns-bench-", dir=args.work_dir) as work:
        filesystem = filesystem_info(Path(work))
        retained = []
        for backend in backends:
            path = Path(work) / f"{backend}.cgns"
            rows = []
            for trial in range(args.trials):
                rows.append(run_trial(args, "write", path, backend, args.size))
                if trial + 1 < args.trials:
                    path.unlink()
            report(writer, rows, filesystem)
            mesh = read_trials(path, filesystem)
            mesh["vertex_extents"] = [args.size] * 3
            mesh["cells"] = (args.size - 1) ** 3
            mesh.setdefault("vertices", args.size ** 3)
            if args.keep_meshes:
                retained.append((path, mesh))
            else:
                save_mesh(mesh)
                path.unlink()

        for path, mesh in retained:
            target = args.results_dir / path.name
            pending = target.with_suffix(".partial.cgns")
            shutil.move(path, pending)
            pending.rename(target)
            mesh["retained_file"] = path.name
            save_mesh(mesh)


def load_config(path):
    with path.open("rb") as source:
        config = tomllib.load(source)

    path_keys = ("exe", "results_dir", "work_dir", "input")
    text_keys = (*path_keys, "backend", "notes")
    int_keys = ("size", "trials", "mpi_ranks")
    for key, value in config.items():
        if key in text_keys:
            if not isinstance(value, str) or (key in path_keys and not value.strip()):
                raise ValueError(f"{path}: {key} must be a string (nonempty for paths)")
        elif key in int_keys:
            if type(value) is not int:
                raise ValueError(f"{path}: {key} must be an integer")
        elif key == "keep_meshes":
            if type(value) is not bool:
                raise ValueError(f"{path}: {key} must be a boolean")
        else:
            raise ValueError(f"{path}: unknown setting {key!r}")
    for key in path_keys:
        if key in config:
            config[key] = path.parent / config[key]
    return config


def main():
    parser = argparse.ArgumentParser(description=__doc__, argument_default=argparse.SUPPRESS)
    parser.add_argument("--config", type=Path, help="TOML scenario file")
    parser.add_argument("--results-dir", type=Path, help="new directory for this run")
    parser.add_argument("--exe", type=Path, help="benchmark executable (default: build/cgns_io)")
    parser.add_argument("--size", type=positive, help="vertices per cube edge (default: 128)")
    parser.add_argument("--trials", type=positive, help="measurements per operation (default: 5)")
    parser.add_argument("--backend", choices=("both", "adf", "hdf5"), help="default: both")
    parser.add_argument("--work-dir", type=Path, help="filesystem to test (default: current directory)")
    parser.add_argument("--input", type=Path, help="run read trials on an existing CGNS file")
    parser.add_argument("--notes", help="additional scenario details to save")
    parser.add_argument("--keep-meshes", action=argparse.BooleanOptionalAction,
                        help="keep the final generated CGNS file per backend in the results directory")
    parser.add_argument("--mpi-ranks", type=positive, help="launch the MPI cube executable with this many ranks")
    overrides = vars(parser.parse_args())
    config_path = overrides.pop("config", None)
    if config_path is not None:
        config_path = config_path.resolve(strict=True)

    settings = {
        "exe": PROJECT_DIR / "build/cgns_io",
        "size": 128,
        "trials": 5,
        "backend": "both",
        "work_dir": Path.cwd(),
        "input": None,
        "notes": "",
        "results_dir": None,
        "keep_meshes": False,
        "mpi_ranks": None,
    }
    if config_path is not None:
        settings.update(load_config(config_path))
    settings.update(overrides)
    args = argparse.Namespace(**settings)
    if args.mpi_ranks is not None:
        if not 1 <= args.mpi_ranks <= args.size or args.input or args.backend != "hdf5":
            parser.error("MPI requires generated cubes, --backend hdf5, and 1 to size ranks")
    if args.results_dir is None:
        parser.error("set results_dir in the config or pass --results-dir")
    if args.backend not in ("both", "adf", "hdf5"):
        parser.error("backend must be both, adf, or hdf5")
    if args.trials < 1:
        parser.error("trials must be positive")
    if args.input is None and args.size < 2:
        parser.error("size must be at least 2")
    args.exe = args.exe.resolve(strict=True)
    if args.input is not None:
        args.input = args.input.resolve(strict=True)
    else:
        args.work_dir = args.work_dir.resolve(strict=True)

    build_info = args.exe.with_name("cgns_io-build.txt")
    build = build_info.read_text() if build_info.is_file() else None
    build_settings = dict(line.split("=", 1) for line in (build or "").splitlines() if "=" in line)
    args.mpi_launcher = build_settings.get("mpi_launcher") or "mpiexec"
    metadata = {
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "host": platform.node(),
        "platform": platform.platform(),
        "python": sys.executable,
        "executable": str(args.exe),
        "executable_sha256": hashlib.sha256(args.exe.read_bytes()).hexdigest(),
        "build": build,
        "build_settings": build_settings,
        "runtime_libraries": subprocess.check_output(["ldd", str(args.exe)], text=True),
        "io_mode": "mpi" if args.mpi_ranks else "serial",
        "mpi_ranks": args.mpi_ranks,
        "OMP_NUM_THREADS": os.environ.get("OMP_NUM_THREADS"),
        "config": str(config_path) if config_path else None,
        "input": str(args.input) if args.input else None,
        "backend": args.backend if args.input is None else None,
        "size": args.size if args.input is None else None,
        "work_dir": str(args.work_dir) if args.input is None else None,
        "trials": args.trials,
        "notes": args.notes,
        "keep_meshes": args.keep_meshes and args.input is None,
        "meshes": [],
    }

    args.results_dir.mkdir(parents=True)
    metadata_path = args.results_dir / "run.json"
    metadata_path.write_text(json.dumps(metadata, indent=2) + "\n")

    def save_mesh(mesh):
        metadata["meshes"].append(mesh)
        updated = metadata_path.with_suffix(".json.tmp")
        updated.write_text(json.dumps(metadata, indent=2) + "\n")
        updated.replace(metadata_path)

    pending = args.results_dir / "trials.partial.csv"
    with pending.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=[
            "trial", "backend", "operation", "payload_bytes", "file_bytes",
            "wall_s", "end_to_end_s", "user_s", "sys_s", "cpu_pct", "payload_mib_s",
            "fs_type", "fs_mount", "fs_source",
        ])
        writer.writeheader()
        run_benchmark(args, writer, save_mesh)
    completed = args.results_dir / "trials.csv"
    pending.rename(completed)
    print(f"Results saved in {completed}", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        sys.exit(f"benchmark: {error}")
