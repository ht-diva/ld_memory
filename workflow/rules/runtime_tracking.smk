# Include once, after ws_path is available. Merge these calls into any existing
# workflow hooks instead of registering a second set of handlers.
import runpy

_haplotype_runtime = runpy.run_path("workflow/scripts/runtime_tracking.py")["RuntimeTracker"](
    ws_path("benchmarks"), ws_path("logs/runtime")
)

onstart:
    _haplotype_runtime.start()

onsuccess:
    _haplotype_runtime.finish("success")
    _haplotype_runtime.plot(
        "workflow/rules/plot_runtimes.smk",
        "workflow/scripts/plot_runtimes.R",
        ws_path(""),
        config.get("runtime_plot_conda_prefix", ".snakemake/conda")
    )

onerror:
    _haplotype_runtime.finish("failed")
