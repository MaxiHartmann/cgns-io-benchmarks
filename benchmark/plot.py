#!/usr/bin/env python3
"""Compare completed CGNS benchmark runs and save a plot."""

import argparse
from collections import defaultdict
import csv
from pathlib import Path
import statistics
import sys


METRICS = {
    "payload_mib_s": "Payload throughput (MiB/s)",
    "wall_s": "Elapsed time (s)",
    "cpu_s": "Total CPU time (s)",
    "cpu_pct": "CPU utilization (%)",
}


def load_samples(directory, metric):
    groups = defaultdict(list)
    with (directory / "trials.csv").open(newline="") as source:
        for row in csv.DictReader(source):
            key = row["operation"], row["backend"], row["payload_bytes"], row["fs_type"]
            value = (float(row["user_s"]) + float(row["sys_s"])
                     if metric == "cpu_s" else float(row[metric]))
            groups[key].append(value)
    if not groups:
        raise ValueError(f"No trials in {directory / 'trials.csv'}")
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+", help="completed result directories")
    parser.add_argument("--metric", choices=METRICS, default="payload_mib_s")
    parser.add_argument("--output", type=Path, required=True, help="PNG, SVG, or PDF output path")
    args = parser.parse_args()

    operations = defaultdict(list)
    names = [path.resolve().name for path in args.runs]
    for directory, name in zip(args.runs, names):
        label = name if names.count(name) == 1 else str(directory)
        for (operation, backend, payload, filesystem), values in load_samples(directory, args.metric).items():
            size = int(payload) / 2**20
            operations[operation].append((f"{label} · {backend} · {size:.4g} MiB · {filesystem}", values))

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(
        len(operations), 1, sharex=True, squeeze=False, layout="constrained",
        figsize=(10, 1.4 * len(operations) + 0.4 * sum(map(len, operations.values()))),
    )
    for axis, (operation, groups) in zip(axes[:, 0], sorted(operations.items())):
        for index, (_, values) in enumerate(groups):
            axis.barh(index, statistics.median(values), color="#c5dbea")
            axis.scatter(values, [index] * len(values), color="#1e5176", s=15, zorder=3)
        axis.set_yticks(range(len(groups)), [label for label, _ in groups])
        axis.invert_yaxis()
        axis.set_xlim(left=0)
        axis.set_title(operation.capitalize(), loc="left")
        axis.grid(axis="x", alpha=0.25)
        axis.set_axisbelow(True)
    axes[-1, 0].set_xlabel(METRICS[args.metric])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.output, dpi=150)
    plt.close(fig)
    print(f"Plot saved to {args.output}")


if __name__ == "__main__":
    try:
        main()
    except (ImportError, KeyError, OSError, ValueError) as error:
        sys.exit(f"plot: {error}")
