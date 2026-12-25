import shlex
from pathlib import Path
from builder.recipe import BuildRecipe
from .buildsystem import BuildSystem
from builder.toolchain import Toolchain
from dataclasses import dataclass

@dataclass
class CMake(BuildSystem):
    """Abstraction for the cmake build system."""
    generator: str | None = None

    _toolchain_file: Path | None = None

    def _is_crossbuild(self, recipe: BuildRecipe) -> bool:
        from builder.recipe import BuildRole
        return (
            recipe.ctx.build_machine.triple != recipe.ctx.target_machine.triple
            and recipe.build_role not in (
                BuildRole.HOST,
                BuildRole.TOOLCHAIN,
            )
        )

    def _generate_toolchain_file(self, recipe: BuildRecipe, toolchain: Toolchain, build_dir: Path) -> Path:
        sysroot = str(recipe.ctx.toolchain_sysroot)
        settings = {
            "CMAKE_SYSTEM_NAME": "Linux",
            "CMAKE_SYSTEM_PROCESSOR": toolchain.target.triple.split("-")[0],
            
            "CMAKE_C_COMPILER": toolchain.cc,
            "CMAKE_CXX_COMPILER": toolchain.cxx,
            "CMAKE_AR": toolchain.ar,
            "CMAKE_RANLIB": toolchain.ranlib,
            "CMAKE_STRIP": toolchain.strip,
            
            "CMAKE_SYSROOT": sysroot,
            "CMAKE_FIND_ROOT_PATH": sysroot,

            # Programs must run on the build machine.
            "CMAKE_FIND_ROOT_PATH_MODE_PROGRAM": "NEVER",
            
            # Libraries, headers and packages must come from target.
            "CMAKE_FIND_ROOT_PATH_MODE_LIBRARY": "ONLY",
            "CMAKE_FIND_ROOT_PATH_MODE_INCLUDE": "ONLY",
            "CMAKE_FIND_ROOT_PATH_MODE_PACKAGE": "ONLY",

            # Avoid accidentally finding packages from CMake's user registry.
            "CMAKE_FIND_USE_PACKAGE_REGISTRY": "FALSE",
            "CMAKE_FIND_USE_SYSTEM_PACKAGE_REGISTRY": "FALSE",
        }

        # Generate lines
        lines = []
        for key, value in settings.items():
            value = str(value).replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f"set({key} \"{value}\")")
        
        # Write to file
        toolchain_file = build_dir / "toolchain.cmake"
        toolchain_file.write_text(
            "\n".join(lines) + "\n",
            encoding="utf-8"
        )

        return toolchain_file

    def prepare(self, recipe: BuildRecipe, toolchain: Toolchain, source_dir: Path, build_dir: Path, dest_dir: Path|None = None) -> None:
        build_dir.mkdir(exist_ok=True, parents=True)

        if self._is_crossbuild(recipe):
            self._toolchain_file = self._generate_toolchain_file(
                recipe=recipe,
                toolchain=toolchain,
                build_dir=build_dir
            )

    def configure(self,
                  recipe: BuildRecipe,
                  toolchain: Toolchain,
                  source_dir: Path, 
                  build_dir: Path,
                  dest_dir: Path|None = None,
                  config_args: list[str]|None = None):
        """
        Configure the cmake project for building.

        Args:
            recipe (BuildRecipe): The recipe to build.
            toolchain (Toolchain): The toolchain to use for the build.
            source_dir (Path): Directory containing the projects source tree.
            build_dir (Path): Directory where the build will be configured.
            config_args (list[str] | None, optional): Additional configuration args. Defaults to None.
        """
        args = [
            toolchain.cmake,
            "-S", str(source_dir / self.source_subdir),
            "-B", str(build_dir)
        ]

        if self.generator:
            args.extend([ "-G", self.generator ])
        
        if self._toolchain_file:
            args.append(
                f"-DCMAKE_TOOLCHAIN_FILE={self._toolchain_file}"
            )

        config_args = (self.config_args or []) + (config_args or [])

        # Ensure cmake prefix
        if not any(arg.startswith("-DCMAKE_PREFIX_PATH") for arg in config_args):
            prefix = (
                f"{recipe.ctx.toolchain_host_tools}/usr"
                if recipe.build_role.name == "HOST" else
                f"{recipe.ctx.toolchain_sysroot}/usr"
            )
            config_args.append(f"-DCMAKE_PREFIX_PATH={prefix}")

        args.extend(config_args)

        recipe.shell.run(shlex.join(args), cwd=build_dir)
        
    def build(self, recipe: BuildRecipe, toolchain: Toolchain, source_dir: Path, build_dir: Path, dest_dir: Path|None = None):
        """
        Compile the project using ``cmake``

        Args:
            recipe (BuildRecipe): The recipe to build.
            toolchain (Toolchain): The toolchain to use for the build.
            build_dir (Path): Directory containing the configured build tree.
        """
        recipe.shell.run(
            f"cmake --build {build_dir} --parallel {recipe.ctx.num_jobs} {shlex.join(self.build_args or [])}",
        )

    def install(self, recipe: BuildRecipe, toolchain: Toolchain, source_dir: Path, build_dir: Path, dest_dir: Path|None = None):
        """
        Install the compiled artifacts using ``cmake --install``.

        If ``dest_dir`` is provided, it is passed to ``cmake`` as a
        ``DESTDIR`` override, allowing for staged or relocatable installations.

        Args:
            recipe (BuildRecipe): The recipe to build.
            toolchain (Toolchain): The toolchain to use for the build.
            build_dir (Path): Directory containing the build output.
            dest_dir (Path | None, optional): Destination override. Defaults to None.
        """
        cmd = [ toolchain.cmake ]
        
        if self.install_args:
            cmd.extend(self.install_args)
        
        cmd.append("--install")
        cmd.append(str(build_dir))

        recipe.shell.run(shlex.join(cmd), cwd=build_dir)