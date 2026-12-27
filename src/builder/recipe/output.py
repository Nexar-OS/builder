import tarfile

from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from .recipe import (
        BuildRecipe,
        BuildRole
    )

from dataclasses import dataclass

from enum import StrEnum, auto

class InstallationDestination(StrEnum):
    """
    `InstallationDestination` describes the destination
    to place a `BuildOutput` into.
    """

    TOOLCHAIN_SYSROOT = auto()
    """
    Build Output will be installed into sysroot directory.
    """

    TOOLCHAIN_HOST_TOOLS = auto()
    """
    Build Ouput will be installed into host tools directory.
    """

    TOOLCHAIN_BINARIES = auto()
    """
    Build Output will be installed into toolchain binaries directory.
    """

    @classmethod
    def from_role(cls, role: "BuildRole") -> "InstallationDestination | None":
        """Generate the `InstallationDestination` from a build role

        Args:
            role (BuildRole): _description_

        Mapping:
            HOST -> TOOLCHAIN_HOST_TOOLS
            SYSROOT -> TOOLCHAIN_SYSROOT
            TOOLCHAIN -> TOOLCHAIN_BINARIES

        Returns:
            InstallationDestination | None: The matching `InstallationDestination` or None if no matching one was found.
        """
        from builder.recipe import BuildRole

        mapping = {
            BuildRole.HOST: InstallationDestination.TOOLCHAIN_HOST_TOOLS,
            BuildRole.SYSROOT: InstallationDestination.TOOLCHAIN_SYSROOT,
            BuildRole.TOOLCHAIN: InstallationDestination.TOOLCHAIN_BINARIES,
        }

        return mapping.get(role, None)

PACKAGE_COMPRESSION_LEVEL = 2

@dataclass
class BuildOutput():
    """
    A `BuildOutput` describes a wrapper around the output produced
    by a `BuildRecipe`s build sequence.
    """

    recipe: "BuildRecipe"

    @property
    def package_path(self) -> Path:
        return (
            self.recipe.ctx.output_dir /
            self.recipe.target.triple /
            self.recipe.identity.target_type /
            self.recipe.identity.name /
            self.recipe.identity.version /
            "rootfs.tar"
        )
    
    @property
    def exists(self) -> bool:
        """
        Returns `True` if the build output exists and is installable.
        """
        return self.package_path.is_file()

    @property
    def build_output_dir(self) -> Path | None:
        """
        Returns the path to the build output of the recipe.
        """
        return self.recipe._dest_dir

    @property
    def is_target(self) -> bool:
        """
        Returns `True` if the build output is intended for target installations.
        """
        from builder.recipe import BuildRole
        return self.recipe.build_role in (
            BuildRole.TARGET,
            BuildRole.SYSROOT,
        )
    
    @property
    def is_native(self) -> bool:
        """
        Returns `True` if the build output is intended to run on the build machine.
        """
        from builder.recipe import BuildRole
        return self.recipe.build_role in (
            BuildRole.HOST,
            BuildRole.TOOLCHAIN,
        )
    
    def pack(self, output_path: Path | None = None) -> bool:
        """Package the build output into a snapshot in a selected location.

        Args:
            output_path (Path): The path to the final snapshot file. (Defaults to `self.package_path`)
        """
        output_path = output_path or self.package_path
        destdir = self.build_output_dir
        
        # No dest dir set
        if not destdir:
            self.recipe.logger.info(f"Cannot pack a recipe that has no destdir ({self.recipe})")
            return False

        # Destdir doesn't exist
        if not destdir.is_dir():
            self.recipe.logger.info(f"Cannot pack a recipe with no existing destdir ({self.recipe})")
            return False
        
        # Destdir is empty
        # We don't need to make a snapshot of no data
        if not any(destdir.iterdir()):
            self.recipe.logger.info(f"Cannot pack a recipe with empty destdir ({self.recipe})")
            return False

        # Recipe needs a rebuild
        # No need to make a snapshot of an outdated output
        if self.recipe.needs_rebuild:
            self.recipe.logger.info(f"Cannot pack a recipe that is marked to need a rebuild ({self.recipe})")
            return False

        # Create snapshot tarball
        output_path.parent.mkdir(exist_ok=True, parents=True)
        with tarfile.open(output_path, "w:gz", compresslevel=PACKAGE_COMPRESSION_LEVEL) as tar:
            tar.add(destdir, arcname=".")
        
        return True
    
    def _unpack(self, dest: Path, package: Path | None = None, exclude_extensions: set[str] | None = None) -> bool:
        """Unpack a build output into a selected destination directory.

        Args:
            dest (Path): The directory to extract the build output into.
            package (Path | None, optional): Path to the compressed build output.
            exclude_extensions (set[str] | None): An optional set of extensions to skip when extracting.
        """
        package = package or self.package_path
        exclude_extensions = exclude_extensions or set()
        
        if not package or not package.is_file():
            self.recipe.logger.info(f"Cannot unpack a recipe with no valid snapshot ({self.recipe})")
            return False

        dest.mkdir(exist_ok=True, parents=True)

        with tarfile.open(package, "r:gz") as tar:
            members = [
                member
                for member in tar.getmembers()
                if Path(member.name).suffix not in exclude_extensions
            ]

            tar.extractall(dest, members=members, filter="fully_trusted")
        
        return True
    
    def delete(self) -> None:
        """
        Completely deletes the packaged build output.
        """

        # Package doesn't exist
        if not self.package_path.exists():
            return
        
        self.package_path.unlink(missing_ok=True)

    def ensure_packed(self) -> bool:
        """
        Ensure the build output was packed.
        If not, pack it.
        """

        # Already packed
        if self.exists:
            return False
        
        return self.pack(
            output_path=self.package_path
        )

    def install_to(self, dest: Path) -> bool:
        """Install the build output into a selected destination.

        Args:
            dest (Path): Directory to place build output into.
        """

        return self._unpack(
            dest=dest,
            package=self.package_path,
            exclude_extensions={
                "la",
            }
        )
    
    def install(self, dest: InstallationDestination) -> bool:
        """Install the build output into a destination type.

        Args:
            dest (InstallationDestination): The destination to install the output into.
        """
        ctx = self.recipe.ctx
        identity = self.recipe.identity

        match dest:
            case InstallationDestination.TOOLCHAIN_SYSROOT:
                if ctx.sysroot_registry.is_valid(identity):
                    return False

                self.install_to(ctx.toolchain_sysroot)
                ctx.sysroot_registry.record(identity)
            
            case InstallationDestination.TOOLCHAIN_HOST_TOOLS:
                if ctx.host_tools_registry.is_valid(identity):
                    return False

                self.install_to(ctx.toolchain_host_tools)
                ctx.host_tools_registry.record(identity)
            
            case InstallationDestination.TOOLCHAIN_BINARIES:
                self.install_to(ctx.toolchain_dir)
        
        return True