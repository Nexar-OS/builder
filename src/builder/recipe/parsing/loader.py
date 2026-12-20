import yaml
from typing import TypeVar, Any
from pathlib import Path

from builder.recipe.parsing.schema import *
from builder.recipe.parsing.conditions import resolve_conditions
from builder.recipe import GenericRecipe, BuildRole, BuildMethod, RecipeMetadata
from builder.utils.data import (
    load_yaml,
    interpolate
)
from builder.utils.logger import warn
from builder.source import *
from builder.version import Version
from builder.version.source import *
from builder.build.system import *
from builder.build.context import BuildContext

def _get_version_vars(version_string: str | None) -> dict[str, str]:
    if not version_string:
        return {}

    version = Version.from_version_string(version_string)

    if not version:
        warn(f"Unconventional version format: '{version_string}'")
        return {}

    return version.dict()

def load_schema(path: Path, variables: dict[str, str]|None = None) -> RecipeSchema | None:
    """
    Loads a recipe schema from a file.

    Args:
        path (Path): The path to the schema file.

    Returns:
        RecipeSchema | None: The loaded schema or None if the file wasn't found or the schema was invalid.
    """

    yaml = load_yaml(path)

    if not yaml:
        return None
    
    if not isinstance(yaml, dict):
        return None

    try:
        vars = {
            **yaml,
            **(variables or {}),
            **_get_version_vars(yaml.get("version")),
        }

        # Resolve conditionals
        yaml = resolve_conditions(
            data=yaml,
            variables=vars
        )

        # Resolve variables
        yaml = interpolate(
            value=yaml,
            variables=vars
        )

        return RecipeSchema.model_validate(yaml)
    except Exception as e:
        warn(
            f"Failed to parse schema for '{path}':\n"
            f"{e}"
        )
        return None

SchemaT = TypeVar("SchemaT", bound=Schema)
ResultT = TypeVar("ResultT")

def _load_class_from_schema(schema: SchemaT, types: dict[type[SchemaT], type[ResultT]]) -> ResultT:
    """
    Create a domain object from a ``Schema``.

    The schema's concrete type is used to select the corresponding domain
    class from ``types``. The schema's ``type`` field is dropped before passing
    it to the constructor.

    Args:
        schema (Schema): The schema to convert.
        types (dict[type, type]): A mapping from schema types to their corresponding domain classes.

    Returns:
        An instance of the domain class.
    """
    source_class = types[type(schema)]
    dump = schema.model_dump()
    dump.pop("type")
    return source_class(**dump)

def load_version_source_from_schema(schema: VersionSourceSchema | None) -> VersionSource | None:
    """
    Loads a version source from its schema.

    Args:
        schema (VersionSourceSchema | None): The schema to load.
    """
    if not schema:
        return None
    
    # Nested version source needs custom handling
    if isinstance(schema, NestedVersionSourceSchema):
        parent = load_version_source_from_schema(schema.parent)
        child = load_version_source_from_schema(schema.child)

        if not parent or not child:
            return None

        return NestedVersionSource(
            parent=parent,
            child=child,
        )

    return _load_class_from_schema(schema, {
        WebVersionSourceSchema: WebVersionSource,
        GithubVersionSourceSchema: GithubVersionSource,
        GitlabVersionSourceSchema: GitlabVersionSource,
    })


def load_source_from_schema(schema: SourceSchema) -> Source:
    """
    Loads a source from its schema.

    Args:
        schema (SourceSchema): The schema to load
    """

    return _load_class_from_schema(schema, {
        TarballSourceSchema: TarballSource,
        FileSourceSchema: FileSource,
        GitSourceSchema: GitSource,
    })

def load_build_system_from_schema(schema: BuildSystemSchema) -> BuildSystem:
    return _load_class_from_schema(schema, {
        AutotoolsSchema: Autotools,
        CMakeSchema: CMake,
        MesonSchema: Meson,
        CargoSchema: Cargo,
        CustomBuildSystemSchema: CustomBuildSystem
    })

def load_recipe_from_schema(ctx: BuildContext, role: BuildRole, schema: RecipeSchema) -> GenericRecipe:
    """
    Loads a ``GenericRecipe`` out of a ``RecipeSchema``

    Args:
        ctx (BuildContext): The context for the build the recipe
                            will be used in.
        role (BuildRole): The role the recipe should be built in.
        schema (RecipeSchema): The schema to load.

    Returns:
        GenericRecipe: The loaded recipe
    """

    build = schema.build

    repo_path = ctx.registry.path(schema.name)
    repo_path = repo_path.parent if repo_path else None

    # Resolve file sources from repo-dir
    sources = []
    for source in schema.sources:
        if source.url.lower().startswith("file://") and repo_path:
            path = Path(source.url.removeprefix("file://"))
            if not path.is_absolute():
                path = repo_path / path
            path = path.resolve()
            source.url = "file://" + str(path)
        
        sources.append(load_source_from_schema(source))

    return GenericRecipe(
        ctx=ctx,
        role=role,
        metadata=RecipeMetadata(
            name=schema.name,
            description=schema.description,
            version=schema.version,
            version_source=load_version_source_from_schema(schema.version_source),
            architecture=ctx.target_machine,
            maintainers=schema.maintainers,
            license=[ schema.license ] if isinstance(schema.license, str) else schema.license,
            homepage=schema.homepage,
            dependencies=schema.dependencies,
            repo=str(repo_path)
        ),
        sources=sources,
        build_method=build.method if build else BuildMethod.OUT_OF_SOURCE,
        build_system=load_build_system_from_schema(build.build_system) if build else None,
        patches=build.patches if build else [],
        prepare_script=build.prepare if build else None,
        post_install_script=build.post_install if build else None,
        env=build.env if build else None
    )


MIRRORS = {
    "gnu": "https://mirrors.edge.kernel.org/gnu/"
}

def load_recipe(recipe_path: Path, role: BuildRole, ctx: BuildContext) -> GenericRecipe | None:
    """
    Loads and parses a recipe from a schema file.

    Args:
        recipe_path (Path): The path to the recipe file.
        role (BuildRole): The role of the recipe.
        ctx (BuildContext): The context for the build the recipe
                            will be used in.

    Returns:
        GenericRecipe | None: The loaded recipe or None if schema was invalid.
    """
    schema = load_schema(recipe_path, {
        "target.libdir": ctx.target_machine.libdir,
        "target.libdir.name": ctx.target_machine.libdir.split("/")[-1],
        "target.triple": ctx.target_machine.triple,
        "target.kernel_arch": ctx.target_machine.kernel_arch,
        "target.arch": ctx.target_machine.arch,
        "target.abi": ctx.target_machine.abi,
        "target.kernel_image.src": ctx.target_machine.kernel_image[0],
        "target.kernel_image.filename": ctx.target_machine.kernel_image[1],
        "build.triple": ctx.build_machine.triple,
        "build.kernel_arch": ctx.build_machine.kernel_arch,
        "build.arch": ctx.build_machine.arch,
        "build.abi": ctx.build_machine.abi,
        "num_jobs": str(ctx.num_jobs),
        "host_tools": str(ctx.toolchain_host_tools),
        "sysroot": str(ctx.toolchain_sysroot),
        "role": str(role.name.upper()),
        
        **{ f"mirror.{key}": value for key, value in MIRRORS.items() }
    })

    if not schema:
        return None

    return load_recipe_from_schema(ctx, role, schema)

def recipe_schema_to_yaml(schema: RecipeSchema) -> str:
    """Encode a ``RecipeSchema`` into yaml format.

    Args:
        schema (RecipeSchema): The schema to encode.
    """
    class IndentDumper(yaml.SafeDumper):
        def increase_indent(self, flow: bool = False, indentless: bool = False) -> None:
            return super().increase_indent(flow, indentless=False)
    
    # Custom representation using the "|" syntax for multi-line strings.
    class LiteralString(str):...
    IndentDumper.add_representer(
        LiteralString, 
        lambda dumper, data:
            dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")
    )

    data = schema.model_dump(
        exclude_none=True,
        mode="json",
        exclude_defaults=True,
    )

    # Convert specific keys to "LiteralString"s to encode them
    # with the `literal_string_representation`.
    def _convert_keys_to_literal(mapping: dict[str, Any], keys: list[str]):
        for key in keys:
            if isinstance(mapping.get(key), str) and "\n" in mapping[key]:
                mapping[key] = LiteralString(mapping[key])

    _convert_keys_to_literal(mapping=data.get("build", {}),
                             keys=[ "prepare", "post_install" ])

    _convert_keys_to_literal(mapping=data.get("build", {}).get("build_system", {}),
                             keys=[ "configure", "build", "install", "prepare" ])

    text = yaml.dump(
        data,
        Dumper=IndentDumper,
        sort_keys=False,
        default_flow_style=False,
        allow_unicode=True
    )

    # Apply custom padding between general "sections"
    lines = text.splitlines()
    result = []

    sections = [
        # Metadata
        "version:", "version_source:", "build:", "sources:", "dependencies:",
        
        # Build config
        "  build_system:", "    config_args:", "    build_args:", "    install_args:",
        
        # hooks
        "  post_install:", "  prepare:", "  patches:", "    build:", "    configure:",
        "    install:", "    prepare:",
        
        # dependencies
        "  required:", "  optional:", "  build:", "  host:"
    ]

    for line in lines:
        if any(line.startswith(s) for s in sections) and result and result[-1] != "":
            result.append("")
        
        result.append(line)

    result = "\n".join(result) + "\n"
    result = result.replace("dependencies:\n", "dependencies:")

    return result