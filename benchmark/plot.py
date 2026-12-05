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
    "end_to_end_s": "End-to-end time (s)",
    "wall_s": "Elapsed time (s)",
    "cpu_s": "Total CPU time (s)",
    "cpu_pct": "CPU utilization (%)",
}


def load_samples(directory, metrics):
    groups = {}
    with (directory / "trials.csv").open(newline="") as source:
        for row in csv.DictReader(source):
            key = row["operation"], row["backend"], row["payload_bytes"], row["fs_type"]
            samples = groups.setdefault(key, defaultdict(list))
            for metric in metrics:
                value = (float(row["user_s"]) + float(row["sys_s"])
                         if metric == "cpu_s" else float(row[metric]))
                samples[metric].append(value)
    if not groups:
        raise ValueError(f"No trials in {directory / 'trials.csv'}")
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+", help="completed result directories")
    parser.add_argument("--metric", choices=METRICS, action="append",
                        help="metric to plot, repeat for more panels (default: payload_mib_s)")
    parser.add_argument("--output", type=Path, required=True, help="PNG, SVG, or PDF output path")
    args = parser.parse_args()
    metrics = list(dict.fromkeys(args.metric or ["payload_mib_s"]))

    operations = defaultdict(list)
    names = [path.resolve().name for path in args.runs]
    for directory, name in zip(args.runs, names):
        label = name if names.count(name) == 1 else str(directory)
        for (operation, backend, payload, filesystem), samples in load_samples(directory, metrics).items():
            size = int(payload) / 2**20
            operations[operation].append((f"{label} · {backend} · {size:.4g} MiB · {filesystem}", samples))

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator

    fig, axes = plt.subplots(
        len(operations), len(metrics), sharex="col", sharey="row", squeeze=False,
        layout="constrained",
        figsize=(10 + 3.2 * (len(metrics) - 1),
                 1.4 * len(operations) + 0.4 * sum(map(len, operations.values()))),
    )
    for row, (operation, groups) in zip(axes, sorted(operations.items())):
        row[0].set_yticks(range(len(groups)), [label for label, _ in groups])
        row[0].invert_yaxis()
        row[0].set_title(operation.capitalize(), loc="left")
        for axis, metric in zip(row, metrics):
            for index, (_, samples) in enumerate(groups):
                values = samples[metric]
                axis.barh(index, statistics.median(values), color="#c5dbea")
                axis.scatter(values, [index] * len(values), color="#1e5176", s=15, zorder=3)
            axis.grid(axis="x", alpha=0.25)
            axis.set_axisbelow(True)
    for axis, metric in zip(axes[-1], metrics):
        axis.set_xlim(left=0)
        axis.xaxis.set_major_locator(MaxNLocator(nbins=5))
        axis.set_xlabel(METRICS[metric])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.output, dpi=150)
    plt.close(fig)
    print(f"Plot saved to {args.output}")


if __name__ == "__main__":
    try:
        main()
    except (ImportError, KeyError, OSError, ValueError) as error:
        sys.exit(f"plot: {error}")
