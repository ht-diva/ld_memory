"""Collect changed Snakemake benchmarks and workflow elapsed time using hooks.

No third-party dependencies. Benchmark paths must be benchmarks/<rule>/<job>.tsv.
One workflow invocation at a time per output workspace, with shared filesystem
visibility for benchmarks. Skipped jobs retain their previous benchmark files
but are excluded from the current run's report.
"""
from collections import defaultdict
import csv
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4
import warnings


JOB_FIELDS = ["rule", "job", "repeat", "seconds", "benchmark"]
STANDARD_FIELDS = ["s", "h:m:s", "max_rss", "max_vms", "max_uss", "max_pss",
                   "io_in", "io_out", "mean_load", "cpu_time"]
EXTENDED_FIELDS = ["jobid", "rule_name", "wildcards", "params", "threads",
                   "cpu_usage", "resources", "input_size_mb"]
NUMERIC_METRICS = ["max_rss", "max_vms", "max_uss", "max_pss", "io_in",
                   "io_out", "mean_load", "cpu_time", "cpu_usage", "threads", "input_size_mb"]
ADDITIVE_METRICS = {"cpu_time", "io_in", "io_out"}


def snakemake_version():
    try:
        return version("snakemake")
    except PackageNotFoundError:
        return None


def benchmark_record(row, rule, job, repeat, path):
    if None in row:
        raise ValueError("benchmark row has more values than headers")
    seconds = float(row["s"])
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("invalid benchmark seconds")
    record = {}
    for key, value in row.items():
        name = key
        if name in JOB_FIELDS:
            name = "benchmark_" + name
            while name in row or name in record:
                name = "benchmark_" + name
        record[name] = value
    record.update(rule=rule, job=job, repeat=repeat, seconds=seconds, benchmark=str(path))
    return record


def numeric_metric(value):
    """Only finite nonnegative scalar measurements; missing is never zero."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) and value >= 0 else None


def metric_unit(metric):
    if metric.startswith("max_") or metric == "input_size_mb":
        return "MiB"
    if metric == "cpu_time":
        return "seconds"
    if metric in ("io_in", "io_out"):
        return "native Snakemake I/O units; see benchmark_schema.json"
    if metric == "threads":
        return "requested threads"
    return "native Snakemake CPU load"


def write_benchmark_reports(directory, jobs):
    """Preserve all source columns and summarize resources without summing peaks."""
    fields = JOB_FIELDS + STANDARD_FIELDS + EXTENDED_FIELDS
    fields += sorted({key for job in jobs for key in job} - set(fields))
    write_tsv(directory / "jobs.tsv", fields, jobs)
    by_rule = defaultdict(list)
    for job in jobs:
        by_rule[job["rule"]].append(job)
    summaries, resources = [], []
    for rule, records in sorted(by_rule.items()):
        times = [job["seconds"] for job in records]
        summary = dict(rule=rule, measurements=len(times), total_seconds=sum(times),
                       mean_seconds=sum(times)/len(times), min_seconds=min(times), max_seconds=max(times))
        for metric in NUMERIC_METRICS:
            values = [value for job in records if (value := numeric_metric(job.get(metric))) is not None]
            stats = dict(measurements=len(values), mean=sum(values)/len(values) if values else "",
                         min=min(values) if values else "", max=max(values) if values else "")
            summary.update({f"{metric}_{key}": value for key, value in stats.items()})
            total = sum(values) if values and metric in ADDITIVE_METRICS else ""
            if metric in ADDITIVE_METRICS:
                summary[f"{metric}_total"] = total
            resources.append(dict(rule=rule, metric=metric, unit=metric_unit(metric),
                                  total=total, **stats))
        summaries.append(summary)
    rule_fields = ["rule", "measurements", "total_seconds", "mean_seconds", "min_seconds", "max_seconds"]
    for metric in NUMERIC_METRICS:
        rule_fields += [f"{metric}_{suffix}" for suffix in ("measurements", "mean", "min", "max")]
        if metric in ADDITIVE_METRICS:
            rule_fields.append(f"{metric}_total")
    write_tsv(directory / "rules.tsv", rule_fields, summaries)
    write_tsv(directory / "resource_summary.tsv",
              ["rule", "metric", "unit", "measurements", "total", "mean", "min", "max"], resources)
    schema = {
        "schema_version": 2,
        "snakemake_version": snakemake_version(),
        "snakemake_version_note": "Installed report-generator version; for recovered historic benchmarks the producing version may differ and cannot be inferred from raw TSV alone.",
        "job_columns": fields,
        "missing_values": "Blank, NA, -, None, nonfinite and unparseable scalar values are excluded from numeric aggregates; never replaced with zero.",
        "raw_fields": "All source columns are preserved verbatim. Structured extended fields remain opaque strings; no evaluation or flattening.",
        "memory": "max_rss/max_vms/max_uss/max_pss are sampled per-job peaks in MiB. max_rss_max is the largest job peak, not a concurrent workflow peak.",
        "io": "io_in/io_out are preserved without conversion. Snakemake documentation says bytes, but v8.30.0 and current source divide counters by 1024**2 (MiB). Confirm the HPC version before interpreting these native units.",
        "cpu": "cpu_time is user+system seconds; mean_load and cpu_usage retain Snakemake's native definitions and are not reinterpreted as percentages or cores.",
        "extended": "Requires Snakemake >=8.11 and --benchmark-extended. input_size_mb can be a file-to-MiB mapping; mappings remain intact, not summed as scalars. threads may also be serialized as a tuple by Snakemake.",
        "summaries": "Means/min/max use available finite nonnegative scalar observations; *_measurements gives coverage. Only cpu_time and I/O have totals; memory peaks are never summed.",
        "sources": [
            "https://snakemake.readthedocs.io/en/latest/snakefiles/rules.html#benchmark-rules",
            "https://github.com/snakemake/snakemake/blob/v8.30.0/snakemake/benchmark.py",
        ],
    }
    (directory / "benchmark_schema.json").write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def write_tsv(path, fields, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


class RuntimeTracker:
    def __init__(self, benchmark_dir, report_dir):
        self.benchmark_dir = Path(benchmark_dir)
        self.report_dir = Path(report_dir)
        self.started = None
        self.finished = False

    def snapshot(self):
        files = {}
        for path in self.benchmark_dir.glob("*/*.tsv"):
            stat = path.stat()
            files[path] = (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size)
        return files

    def start(self):
        self.finished = False
        self.started = time.perf_counter()
        self.started_at = timestamp()
        self.before = self.snapshot()
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ") + "_" + uuid4().hex[:8]
        self.run_dir = self.report_dir / run_id
        self.run_dir.mkdir(parents=True, exist_ok=False)
        # Preserve evidence of an interrupted run even if no finish hook executes.
        self.write_run("running", None, [], [])

    def write_run(self, status, elapsed, jobs, errors):
        report = {
            "status": status,
            "started_at_utc": self.started_at,
            "finished_at_utc": timestamp() if elapsed is not None else None,
            "total_elapsed_seconds": elapsed,
            "benchmarked_job_seconds": sum(job["seconds"] for job in jobs),
            "benchmark_records": len(jobs),
            "schema_version": 2,
            "snakemake_version": snakemake_version(),
            "metric_measurements": {metric: sum(numeric_metric(job.get(metric)) is not None for job in jobs)
                                    for metric in NUMERIC_METRICS},
            "largest_job_max_rss_mib": max((value for job in jobs
                if (value := numeric_metric(job.get("max_rss"))) is not None), default=None),
            "extended_benchmark_records": sum(bool(job.get("rule_name")) for job in jobs),
            "benchmark_read_errors": errors,
            "scope": "Elapsed time from onstart to finish hook; job times only for changed benchmarks in this invocation.",
        }
        (self.run_dir / "run.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    def finish(self, status):
        if self.started is None or self.finished:
            return  # e.g. a failure before onstart
        elapsed = time.perf_counter() - self.started
        jobs, errors = [], []
        for path, signature in sorted(self.snapshot().items()):
            if self.before.get(path) == signature:
                continue
            try:
                with path.open(encoding="utf-8-sig", newline="") as handle:
                    reader = csv.DictReader(handle, delimiter="\t")
                    if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
                        raise ValueError("missing or duplicate benchmark headers")
                    rows = list(reader)
                if not rows:
                    raise ValueError("empty benchmark")
                measured = []
                for repeat, row in enumerate(rows, 1):
                    measured.append(benchmark_record(row, path.parent.name, path.stem, repeat, path))
                jobs.extend(measured)
            except (OSError, KeyError, TypeError, ValueError, csv.Error) as error:
                errors.append(f"{path}: {error}")

        write_benchmark_reports(self.run_dir, jobs)
        self.write_run(status, elapsed, jobs, errors)
        self.finished = True
        for error in errors:
            warnings.warn(f"Runtime report: {error}")
        print(f"Runtime report: {self.run_dir} (workflow elapsed: {elapsed:.3f} s; {status})")

    def plot(self, rule_file, script_file, workspace, conda_prefix):
        """Run the plotting rule after reports exist, without parent hooks/locks.

        The child uses a separate working directory and the same Conda cache,
        so no --nolock is needed and the analysis workflow is never re-entered.
        A plotting failure is surfaced without replacing the analysis timings.
        """
        if not self.finished:
            raise RuntimeError("Finish the timing report before plotting it.")
        report = json.loads((self.run_dir / "run.json").read_text(encoding="utf-8"))
        if report["status"] != "success":
            raise RuntimeError("Automatic plotting requires a successful analysis run.")
        run_dir = self.run_dir.resolve()
        child_workdir = run_dir / ".plot_workflow"
        child_workdir.mkdir(exist_ok=True)
        command = [
            sys.executable, "-m", "snakemake",
            "--snakefile", str(Path(rule_file).resolve()),
            "--directory", str(child_workdir),
            "--cores", "1", "--executor", "local",
            "--profile", "none", "--workflow-profile", "none",
            "--software-deployment-method", "conda",
            "--conda-prefix", str(Path(conda_prefix).resolve()),
            "--config",
            "_runtime_plot_workspace=" + json.dumps(str(Path(workspace).resolve())),
            "_runtime_plot_script=" + json.dumps(str(Path(script_file).resolve())),
            "--", str(run_dir / "plots"),
        ]
        env = os.environ.copy()
        # Ignore parent command-line defaults, including inherited cluster profiles.
        for key in ("SNAKEMAKE_PROFILE", "SNAKEMAKE_WORKFLOW_PROFILE", "SNAKEMAKE_LOCAL_CORES", "SNAKEMAKE_CORES"):
            env.pop(key, None)
        status_file = run_dir / "plots_status.json"
        log_file = run_dir / "plot_workflow.log"

        def save_status(status, error=None):
            status_file.write_text(json.dumps(dict(status=status, log=str(log_file),
                                                  error=error), indent=2) + "\n", encoding="utf-8")

        save_status("running")
        try:
            with log_file.open("w", encoding="utf-8") as log:
                subprocess.run(command, check=True, stdout=log, stderr=subprocess.STDOUT, env=env)
            expected = [run_dir / "plots" / name for name in (
                "runtime_figures.pdf", "runtime_vs_variants.png",
                "runtime_heatmap.png", "runtime_composition.png",
                "peak_memory_vs_variants.png", "peak_memory_heatmap.png",
                "cpu_io_by_job.png", "benchmark_report.html")]
            if any(not path.is_file() for path in expected):
                raise RuntimeError("Plotting finished without the expected figures.")
        except (OSError, subprocess.CalledProcessError, RuntimeError) as error:
            save_status("failed", str(error))
            raise RuntimeError(f"Runtime plotting failed; analysis timings are saved. See {log_file}") from error
        save_status("success")
        print(f"Runtime plots: {run_dir / 'plots'}")


def enrich_existing_report(jobs_file, output_dir, project_dir="."):
    """Recover metrics for an existing report from its original raw benchmarks.

    Runtime consistency is checked to reject benchmarks overwritten by later
    jobs. No pipeline execution or new resource measurements are performed.
    """
    jobs_file, output_dir = Path(jobs_file), Path(output_dir)
    if output_dir.resolve() == jobs_file.parent.resolve():
        raise ValueError("Use a separate output directory to preserve the original report.")
    with jobs_file.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        if not reader.fieldnames or not set(JOB_FIELDS) <= set(reader.fieldnames):
            raise ValueError("The source jobs.tsv lacks required columns.")
        source = list(reader)
    jobs, seen, cache = [], set(), {}
    for original in source:
        key = (original["rule"], original["job"], original["repeat"])
        if key in seen:
            raise ValueError(f"Duplicate rule/job/repeat: {key}")
        seen.add(key)
        path = Path(original["benchmark"])
        if not path.is_absolute():
            path = Path(project_dir) / path
        if path not in cache:
            with path.open(encoding="utf-8-sig", newline="") as handle:
                raw = csv.DictReader(handle, delimiter="\t")
                if not raw.fieldnames or len(raw.fieldnames) != len(set(raw.fieldnames)):
                    raise ValueError(f"Missing or duplicate benchmark headers: {path}")
                cache[path] = list(raw)
        repeat = int(original["repeat"])
        if not 1 <= repeat <= len(cache[path]):
            raise ValueError(f"Missing benchmark repeat {repeat}: {path}")
        record = benchmark_record(cache[path][repeat - 1], original["rule"], original["job"], repeat, original["benchmark"])
        if not math.isclose(record["seconds"], float(original["seconds"]), rel_tol=1e-6, abs_tol=1e-4):
            raise ValueError(f"Benchmark runtime changed since original report; refusing to mix runs: {path}")
        jobs.append(record)
    output_dir.mkdir(parents=True, exist_ok=True)
    write_benchmark_reports(output_dir, jobs)
    (output_dir / "enrichment.json").write_text(json.dumps(dict(
        source_jobs=str(jobs_file.resolve()), enriched_at_utc=timestamp(),
        records=len(jobs), note="Recovered existing metrics; no new measurements or workflow elapsed time."), indent=2) + "\n", encoding="utf-8")
    return output_dir


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Recover full metrics from the raw benchmarks referenced by an existing jobs.tsv.")
    parser.add_argument("--from-jobs", required=True, type=Path)
    parser.add_argument("--outdir", required=True, type=Path)
    parser.add_argument("--project-dir", default=Path("."), type=Path,
                        help="Resolve relative benchmark paths against this project root.")
    args = parser.parse_args()
    try:
        print(enrich_existing_report(args.from_jobs, args.outdir, args.project_dir))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Cannot enrich benchmark report: {error}\n")
