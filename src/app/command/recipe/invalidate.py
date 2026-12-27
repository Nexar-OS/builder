from dataclasses import dataclass

from builder.build import BuildContext
from builder.recipe import BuildRole
from builder.utils.logger import error
from ..command import CLICommand, CLIArgument

@dataclass
class InvalidateCommand(CLICommand):
    name = "invalidate"

    recipes: list[str] = CLIArgument(
        type=str,
        help="Pass one or multiple recipe(s) to invalidate.",
        positional=True
    ).arg(parse=list[str])

    role: str = CLIArgument(
        type=str,
        help="Set the role to invalidate.",
        flags=("--role", "-rl"),
        metavar="/".join( x.name for x in list(BuildRole) )
    ).arg()

    use_all: bool = CLIArgument(
        type=bool,
        help="Select all available recipes over all repositories passed to the registry.",
        flags=("--all", "-a")
    ).arg()

    def handle(self, ctx: BuildContext):
        if self.use_all:
            recipe_names: list[str] = list(ctx.registry.all)
        else:
            recipe_names: list[str] = self.recipes
        
        if not recipe_names:
            error("Please pass one or more recipes to invalidate.")
            return

        role: BuildRole = BuildRole.TARGET
        if self.role:
            valid = False
            for b in list(BuildRole):
                if b.name.lower() == self.role.lower():
                    valid = True
                    role = b
                    break
            
            if not valid:
                error(f"Invalid build role '{self.role}'")

        for recipe_name in sorted(recipe_names):
            recipe = ctx.registry.getOrThrow(
                name=recipe_name,
                role=role,
                ctx=ctx
            )

            print(f"Invalidating recipe '{recipe}'...")

            # Invalidate metadata files
            ctx.build_registry.invalidate(recipe.identity)
            ctx.sysroot_registry.invalidate(recipe.identity)
            ctx.host_tools_registry.invalidate(recipe.identity)

            # Delete build output
            recipe.build_output.delete()