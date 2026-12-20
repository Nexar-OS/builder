from builder.recipe.parsing import *

print(
    resolve_conditions(
        data={
            "$when": {
                "condition": "(${role} == HOST) != True", # = False
                "then": "hello",
                "else": "bye"
            }
        },
        variables={
            "role": "HOST"
        }
    )
)