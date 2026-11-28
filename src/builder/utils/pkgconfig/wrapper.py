from pathlib import Path

from typing import TYPE_CHECKING, Literal
if TYPE_CHECKING:
    from builder.build import BuildContext

def _create_wrapper(dir: Path, role: Literal["target", "host"]) -> Path:
    """Copies a specific wrapper into a staging directory.

    Args:
        dir (Path): Directory to place the wrapper into.
        role (Literal): The type of wrapper.
    """
    dir.mkdir(exist_ok=True, parents=True)
    wrapper_file = (dir / role)

    src_package = Path(__file__).parent
    src_file = src_package / f"pkgconfig_wrapper_{role}.py"
    wrapper_src = src_file.read_text()

    wrapper_file.touch(mode=755, exist_ok=True)
    wrapper_file.write_text(wrapper_src)
    wrapper_file.chmod(0o755)

    return wrapper_file
    

def TARGET_WRAPPER(ctx: "BuildContext"):
    return _create_wrapper(
        dir=ctx.build_dir / "pkg-config-wrapper",
        role="target",
    )

def HOST_WRAPPER(ctx: "BuildContext"):
    return _create_wrapper(
        dir=ctx.build_dir / "pkg-config-wrapper",
        role="host",
    )