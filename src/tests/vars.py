from pathlib import Path
from builder.toolchain import NativeToolchain
from builder.build import (
    BuildContext,
    detect_machine,
    detect_parallelism,
    Target
)
from builder.recipe import RecipeRegistry
from builder.utils.logger import create_default_logger

create_default_logger(None)

max_workers, num_jobs = detect_parallelism()

ctx = BuildContext(
    registry                = RecipeRegistry([
                                    Path(__file__).parent.parent / "recipe",
                                ]),
    build_dir               = Path("build").resolve(),
    staging_dir             = Path("build/staging").resolve(),
    metadata_dir            = Path("build/.metadata").resolve(),
    output_dir              = Path("build/out").resolve(),
    build_machine           = detect_machine(),
    target_machine          = Target.X86_64,
    toolchain               = NativeToolchain.get(),
    toolchain_dir           = Path("build/toolchain/binaries").resolve(),
    toolchain_sysroot       = Path("build/toolchain/sysroot").resolve(),
    toolchain_host_tools    = Path("build/toolchain/host_tools").resolve(),
    num_jobs                = num_jobs,
    verbose_build_logs      = False,
)