import os
from pathlib import Path
import shutil
import shlex

from typing import Mapping, TYPE_CHECKING
from dataclasses import dataclass, field
from enum import StrEnum, auto
from builder.utils import pkgconfig

if TYPE_CHECKING:
    from .context import BuildContext
    from builder.toolchain import Toolchain


class EnvironmentProfile(StrEnum):
    """
    Identify the intended purpose of a subprocess environment.
    """

    NATIVE = auto()
    """
    Clean, isolated shell environment of the build machine.

    Provides access to the build machine's native binaries and libraries.
    """

    HOST_TOOLS = auto()
    """
    Native build environment extended with a dedicated host-tools directory.
    """

    TARGET = auto()
    """
    Isolated cross-compilation environment for building target binaries.
    """

# Variables that MUST NOT leak from one package-discovery configuration
# into another one.
_PKG_CONFIG_VARIABLES = (
    "PKG_CONFIG",
    "PKGCONFIG",
    "PKG_CONFIG_SYSROOT_DIR",
    "PKG_CONFIG_LIBDIR",
)

# Compiler variables commonly inherited by build systems.
_COMPILER_VARIABLES = (
    "CC", "CPP", "CXX", "AR", "AS", "LD", "NM", "RANLIB", "STRIP",
    "OBJCOPY", "OBJDUMP", "READELF", "OBJC",
    "CFLAGS", "CPPFLAGS", "CXXFLAGS", "LDFLAGS", "MAKEFLAGS",
    "ASFLAGS", "FCFLAGS", "MFLAGS", "GNUMAKEFLAGS", "F77", "F90"
)

# cross-aware build systems have their own host-compiler variables.
_HOST_VARIABLES = (
    "HOSTCC", "HOSTCPP", "HOSTCXX", "HOSTAR", "HOSTAS", "HOSTLD",
    "HOSTNM", "HOSTRANLIB", "HOSTSTRIP", "HOSTOBJCOPY", "HOSTOBJDUMP",
    "HOSTREADELF", "OBJC", "HOSTCFLAGS", "HOSTCPPFLAGS", "HOSTCXXFLAGS",
    "HOSTLDFLAGS", "HOSTLDLIBS", "HOSTPKG_CONFIG", "HOSTRUSTC", "CC_FOR_BUILD",
    "CXX_FOR_BUILD", "PKG_CONFIG_FOR_BUILD"
)

# Build-related variables which may otherwise leak from
# the invoking shell or from a previous configuration.
_BUILD_VARIABLES = (
    "SYSROOT",
    "CMAKE_TOOLCHAIN_FILE",
    "CMAKE_SYSROOT",
    "CMAKE_PREFIX_PATH",
    "CMAKE_FIND_ROOT_PATH",
    "CMAKE_INCLUDE_PATH",
    "CMAKE_FRAMEWORK_PATH"
    "PKG_CONFIG_ALLOW_SYSTEM_CFLAGS",
    "PKG_CONFIG_ALLOW_SYSTEM_LIBS",
)

def _native_tool(name: str) -> str:
    """
    Return the full native filesystem path of an executable
    according to the hosts environment $PATH variable.
    """
    return shutil.which(name) or name

def _pkgconfig_dirs(fsroot: Path) -> list[Path]:
    return [
        fsroot / "usr/lib/pkgconfig",
        fsroot / "usr/lib64/pkgconfig",
        fsroot / "usr/share/pkgconfig",
    ]

def _library_dirs(fsroot: Path, triple: str | None = None) -> list[Path]:
    result = [
        fsroot / "usr/lib",
        fsroot / "usr/lib64"
    ]

    if triple is not None:
        result.extend([
            fsroot / "usr/lib" / triple,
            fsroot / "usr/lib64" / triple,
        ])
    
    return result

def _host_pkg_config(ctx: "BuildContext") -> str:
    """
    Return a command for pkg-config in the staged host-tools domain.

    A staged .pc file usually expects PKG_CONFIG_SYSROOT_DIR to match
    the `ctx.toolchain_host_tools`-directory in order for the -I/-L outputs
    to point at the `{ctx.toolchain_host_tools}/usr`, not the build-machine's
    /usr.
    """

    prefix = ctx.toolchain_host_tools
    
    # Host-tools might have its own pkg-config variant
    # in that case use it.
    staged_pkg_config = prefix / "usr/bin/pkg-config"
    use_staged_pkg_config = (
        staged_pkg_config.is_file() and
        os.access(staged_pkg_config, os.X_OK)
    )
    
    env = _native_tool("env")
    pc_path = os.pathsep.join(str(path) for path in _pkgconfig_dirs(prefix))
    ld_libraries = os.pathsep.join(str(path) for path in _library_dirs(prefix, ctx.build_machine.triple))

    command = [ env ]

    # Unset all package discovery variables that
    # might otherwise leak from the cross-toolchain.
    for variable in _PKG_CONFIG_VARIABLES:
        command.extend([ "-u", variable ])
    
    if not use_staged_pkg_config:
        # Avoid letting the host-tools runtime path override libraries
        # needed by the systems pkg-config executable.
        command.extend([ "-u", "LD_LIBRARY_PATH" ])

    # Build pkg-config environment
    command.extend([
        f"PKG_CONFIG_SYSROOT_DIR={prefix}",
        f"PKG_CONFIG_LIBDIR={pc_path}"
    ])
    if use_staged_pkg_config:
        command.append(f"LD_LIBRARY_PATH={ld_libraries}")

    # Append final executable
    command.append(
        str(staged_pkg_config) if use_staged_pkg_config
        else _native_tool("pkg-config")
    )

    return shlex.join(command)

@dataclass
class Environment:
    """
    Immutable snapshot of a subprocess environment.
    """
    profile: EnvironmentProfile
    variables: Mapping[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict[str, str]:
        """Return a mutable copy suitable for `subprocess.run(env=...)`."""
        return dict(self.variables)
    
    def get(self, key: str, default: str | None = None) -> str | None:
        """Return an environment variable without exposing the mapping."""
        return self.variables.get(key, default)
    
    def derive(self,
               *,
               overrides: Mapping[str, str] | None = None,
               unset: tuple[str, ...] = ()) -> "Environment":
        """Create a new environment with command-specific modifications.

        This function does not modify the current instance of the environment.
        It will only construct a new, modified variant.

        Args:
            overrides (Mapping[str, str] | None, optional): Optioanl variables to add and/or override from the current environemnt. Defaults to None.
            unset (tuple[str, ...], optional): Optional variables to completely remove from the new environment. Defaults to ().

        Returns:
            Environment: A new and modified environment.
        """
        variables = self.as_dict()

        # Unset keys
        for key in unset:
            variables.pop(key, None)

        # Apply overrides
        if overrides:
            variables.update(overrides)

        return Environment(
            profile=self.profile,
            variables=variables
        )

    @classmethod
    def native(cls,
               ctx: "BuildContext",
               *,
               inherit: bool = True) -> "Environment":
        """Construct an environment for native build-machine commands.

        The native environment uses the build machine's ordinary compiler
        and package discovery.

        Args:
            inherit (bool, optional): Whether to inherit the caller's general environment. Defaults to True.
        """

        variables = os.environ.copy() if inherit else {}

        # Remove inherited variables that might conflict.
        for key in (
            *_COMPILER_VARIABLES,
            *_PKG_CONFIG_VARIABLES,
            *_BUILD_VARIABLES,
            *_HOST_VARIABLES,
            "HOSTPKG_CONFIG",
            "LD_LIBRARY_PATH"
        ):
            variables.pop(key, None)

        # Resolve build-machine tools now. Later, a staged PATH
        # might be added, so bare names could be shadowed.
        native_tools = {
            "CC": "gcc",
            "CXX": "g++",
            "AR": "ar",
            "AS": "as",
            "LD": "ld",
            "NM": "nm",
            "RANLIB": "ranlib",
            "STRIP": "strip",
            "OBJCOPY": "objcopy",
            "OBJDUMP": "objdump",
            "READELF": "readelf",
            "PKG_CONFIG": "pkg-config",
        }
        variables.update({
            variable: _native_tool(tool)
            for variable, tool in native_tools.items()
        })

        # Add toolchain binaries to path
        current_path = variables.get("PATH", "")
        variables["PATH"] = os.pathsep.join([
            str(ctx.toolchain_dir / "usr/bin"),
            *current_path.split(os.pathsep)
        ])

        return cls(
            profile=EnvironmentProfile.NATIVE,
            variables=variables,
        )
    
    @classmethod
    def host_tools(cls,
                   ctx: "BuildContext",
                   *,
                   inherit: bool = True) -> "Environment":
        """Generate the environment for staged native host dependencies.

        Native executables and libraries are expected to be staged in
        `ctx.toolchain_host_tools`. This profile deliberately uses host-side
        package metadata rather than target sysroot metadata to prevent
        cross-compilation issues.
        """
        variables = cls.native(ctx=ctx, inherit=inherit).as_dict()

        prefix = Path(ctx.toolchain_host_tools)
        host_bin = prefix / "usr" / "bin"

        # Add host_bin to PATH.
        variables["PATH"] = os.pathsep.join(part for part in
            (
                str(host_bin),
                variables.get("PATH", "")
            )
            if part
        )

        # CMake find_package/find_library checks the staged host prefix first
        variables["CMAKE_PREFIX_PATH"] = str(prefix / "usr")
        variables["CMAKE_INCLUDE_PATH"] = str(prefix / "usr" / "include")
        variables["CMAKE_LIBRARY_PATH"] = os.pathsep.join(
            str(path)
            for path in _library_dirs(prefix)
        )

        # Ensure clean pkg-config search
        variables.pop("PKG_CONFIG_SYSROOT_DIR", None)
        variables.pop("PKG_CONFIG_LIBDIR", None)
        variables.pop("PKG_CONFIG_PATH", None)

        # Employ a pkg-config wrapper to search both host_tools
        # and native machine pkg-config database directories.
        variables["HOST_TOOLS_PREFIX"] = str(prefix)
        variables["PKG_CONFIG_SYSROOT_DIR"] = str(prefix)
        variables["PKG_CONFIG"] = str(pkgconfig.HOST_WRAPPER(ctx))
        variables["PKGCONFIG"] = variables["PKG_CONFIG"]

        # Host-side runtime lookup, when needed, may use staged host
        # libraries.
        variables["LD_LIBRARY_PATH"] = os.pathsep.join(
            str(path) for path in
            _library_dirs(prefix, ctx.build_machine.triple)
        )

        return cls(
            profile=EnvironmentProfile.HOST_TOOLS,
            variables=variables,
        )
    
    @classmethod
    def target(cls,
               ctx: "BuildContext",
               *,
               inherit: bool = True,
               toolchain: "Toolchain | None" = None) -> "Environment":
        """Construct an environment for cross-compilation.

        The compiler and sysroot come from the supplied toolcahin.
        Target pkg-config metadata is isolated to directories inside
        the toolchain's sysroot.
        
        Args:
            ctx (BuildContext): The build context of which to use the toolchain of.
            inherit (bool, optional): Whether to inherit the caller's general environment. Defaults to True.
            toolchain (Toolchain | None): An optional toolchain-overwrite to use for cc.
        """

        toolchain = toolchain or ctx.toolchain

        env = cls.from_toolchain(
            toolchain=toolchain,
            profile=EnvironmentProfile.TARGET,
            inherit=inherit,
        )
        variables = env.as_dict()

        # Native build tools may be launched by a target build system
        # (e.g. KBuild). These are explicit host-sided tools.
        host_tools = {
            "HOSTCC": "gcc",
            "HOSTCXX": "g++",
            "HOSTAR": "ar",
            "HOSTAS": "as",
            "HOSTLD": "ld",
            "HOSTNM": "nm",
            "HOSTRANLIB": "ranlib",
            "HOSTSTRIP": "strip",
            "HOSTOBJCOPY": "objcopy",
            "HOSTOBJDUMP": "objdump",
            "HOSTREADELF": "readelf",
            "CC_FOR_BUILD": "gcc",
            "CXX_FOR_BUILD": "g++",
        }

        variables.update({
            variable: _native_tool(tool)
            for variable, tool in host_tools.items()
        })

        variables["HOSTPKG_CONFIG"] = _host_pkg_config(ctx)

        # Set PKG_CONFIG env.
        variables["PKG_CONFIG_SYSROOT_DIR"] = str(toolchain.sysroot.resolve())
        variables["PKG_CONFIG_LIBDIR"] = str(toolchain.pkg_config_libdir)
        variables["PKG_CONFIG_PATH"] = ""

        # Make staged host utilities discoverable.
        host_bin = (ctx.toolchain_host_tools / "usr" / "bin").resolve()
        current_path = variables.get("PATH", "")
        path_entries = [
            e for e in current_path.split(os.pathsep)
            if e and e != str(host_bin)
        ]
        
        variables["PATH"] = os.pathsep.join([
            str(host_bin),
            *path_entries
        ])

        variables["LD_LIBRARY_PATH"] = os.pathsep.join(
            str(path) for path in
            _library_dirs(ctx.toolchain_host_tools, ctx.build_machine.triple)
        )

        return cls(
            profile=EnvironmentProfile.TARGET,
            variables=variables,
        )

    @classmethod
    def from_toolchain(
        cls,
        toolchain: "Toolchain",
        *,
        profile: EnvironmentProfile,
        inherit: bool = True
    ) -> "Environment":
        """Construct an environment from an existing toolchain.

        This method bridges the Toolchain abstraction with the
        build Environments.

        Args:
            toolchain (Toolchain): Toolchain providing paths, flags and binaries.
            profile (EnvironmentProfile): Purpose associated with this environment.
            inherit (bool, optional): Whether to inherit the caller's general environment. Defaults to True.
        """

        variables = os.environ.copy() if inherit else {}

        # Clean up environ
        for key in (
            # Never allow the caller's pkg-config settings to override the
            # package-discovery chosen for this toolchain.
            *_PKG_CONFIG_VARIABLES,
            *_HOST_VARIABLES,

            # Remove build flags inherited from native toolchain.
            *_COMPILER_VARIABLES,
            *_BUILD_VARIABLES
        ):
            variables.pop(key, None)

        # Apply the toolchain's configured environment first.
        toolchain_env = dict(toolchain.env)
        variables.update(toolchain_env)

        return cls(
            profile=profile,
            variables=variables,
        )

    @classmethod
    def from_context(
        cls,
        ctx: "BuildContext",
        profile: EnvironmentProfile,
        *,
        inherit: bool = True
    ) -> "Environment":
        """Construct an environment using the build context.

        Args:
            ctx (BuildContext): Build context supplying machine, toolchain and prefix data.
            profile (EnvironmentProfile): Requested environment profile.
            inherit (bool, optional): Whether to inherit the caller's general environment. Defaults to True.
        
        Returns:
            (Environment): The environment for the requested profile.
        """
        match profile:
            case EnvironmentProfile.NATIVE:
                return cls.native(ctx=ctx, inherit=inherit)
            
            case EnvironmentProfile.HOST_TOOLS:
                return cls.host_tools(
                    ctx=ctx,
                    inherit=inherit
                )

            case EnvironmentProfile.TARGET:
                return cls.target(
                    ctx=ctx,
                    inherit=inherit,
                )
        
            case _:
                raise ValueError(f"Unsupported environment profile: {profile!r}")
    
    def __repr__(self) -> str:
        import json
        return (
            f"Environment({self.profile.name.upper()}) " +
            json.dumps(
                self.as_dict(),
                indent=4
            )
        )