from pathlib import Path
from pydantic import BaseModel, Field
from typing import Literal, Annotated, Union
from builder.recipe import BuildMethod
from builder.recipe import Dependencies

class Schema(BaseModel):
    ...

class AutotoolsSchema(Schema):
    type: Literal["autotools"]
    disable_fakeroot: bool = False
    skip_build: bool = False
    install_target: str | None = "install"
    config_args: list[str] | None = None
    build_args: list[str] | None = None
    install_args: list[str] | None = None
    source_subdir: str = ""

class CMakeSchema(Schema):
    type: Literal["cmake"]
    config_args: list[str] | None = None
    build_args: list[str] | None = None
    install_args: list[str] | None = None
    generator: str | None = None
    source_subdir: str = ""

class MesonSchema(Schema):
    type: Literal["meson"]
    disable_fakeroot: bool = False
    use_pkgconf_wrapper: bool = True
    config_args: list[str] | None = None
    build_args: list[str] | None = None
    install_args: list[str] | None = None
    install_target: str | None = None
    source_subdir: str = ""
    additional_binaries: list[str] | None = None

class CargoSchema(Schema):
    type: Literal["cargo"]
    disable_fakeroot: bool = False
    release: bool = True
    locked: bool = True
    offline: bool = False
    install_subdir: str | None = None
    config_args: list[str] | None = None
    build_args: list[str] | None = None
    install_args: list[str] | None = None

class CustomBuildSystemSchema(Schema):
    type: Literal["custom"]
    prepare: str | None = None
    configure: str | None = None
    build: str | None = None
    install: str | None = None
    disable_fakeroot: bool = False

BuildSystemSchema = Annotated[
    Union[AutotoolsSchema, CMakeSchema, MesonSchema, CargoSchema, CustomBuildSystemSchema],
    Field(discriminator="type")
]

class BuildSchema(Schema):
    method: BuildMethod
    build_system: BuildSystemSchema
    patches: list[Path] | None = None
    prepare: str | None = None
    post_install: str | None = None
    env: dict[str, str] | None = None

class FileSourceSchema(Schema):
    type: Literal["file"]
    name: str
    url: str
    filename: str | None = None
    md5hash: str | None = None

class TarballSourceSchema(Schema):
    type: Literal["tarball"]
    name: str
    url: str
    filename: str | None = None
    md5hash: str | None = None
    strip_top_level: bool = True

class GitSourceSchema(Schema):
    type: Literal["git"]
    name: str
    url: str
    branch: str | None = None
    commit: str | None = None
    depth: int | None = None
    dest_name: str | None = None

SourceSchema = Annotated[
    Union[FileSourceSchema, TarballSourceSchema, GitSourceSchema],
    Field(discriminator="type")
]

class WebVersionSourceSchema(Schema):
    type: Literal["web"]
    url: str
    regex: str

class GithubVersionSourceSchema(Schema):
    type: Literal["github"]
    repo: str
    include_prereleases: bool = False
    identifier: str = "releases"
    note_filter: str | None = None

class GitlabVersionSourceSchema(Schema):
    type: Literal["gitlab"]
    repo: str
    include_prereleases: bool = False
    base_url: str | None = None
    identifier: str = "releases"
    note_filter: str | None = None

class NestedVersionSourceSchema(Schema):
    type: Literal["nested"]
    parent: "VersionSourceSchema"
    child: "VersionSourceSchema"

VersionSourceSchema = Annotated[
    Union[WebVersionSourceSchema, GithubVersionSourceSchema, GitlabVersionSourceSchema, NestedVersionSourceSchema],
    Field(discriminator="type")
]

class RecipeSchema(Schema):
    name: str
    homepage: str
    license: str | list[str]
    description: str
    version: str
    version_source: VersionSourceSchema | None = None
    maintainers: list[str] | None = None
    dependencies: Dependencies | None = None
    sources: list[SourceSchema] = []
    build: BuildSchema | None = None