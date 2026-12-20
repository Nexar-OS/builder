import ast
import operator
from typing import Any

class ConditionError(Exception):
    """Exception thrown by condition parsing errors."""

# Sentinal for missing results.
_MISSING = object()

_OPERATORS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b
}

def _eval(
    node: ast.AST
) -> Any:
    if isinstance(node, ast.Name):
        return node.id
    
    if isinstance(node, ast.Constant):
        return node.value
    
    if isinstance(node, ast.BoolOp):
        values = [
            bool(_eval(item))
            for item in node.values
        ]

        if isinstance(node.op, ast.And):
            return all(values)
        
        if isinstance(node.op, ast.Or):
            return any(values)

    if isinstance(node, ast.UnaryOp):
        if isinstance(node.op, ast.Not):
            return not _eval(node.operand)

    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        values = [
            _eval(item)
            for item in node.elts
        ]

        if isinstance(node, ast.Tuple):
            return tuple(values)
        
        if isinstance(node, ast.Set):
            return set(values)
        
        return list(values)

    if isinstance(node, ast.Compare):
        left = _eval(node.left)

        for operation, comparator in zip(
            node.ops,
            node.comparators,
        ):
            right = _eval(comparator)

            function = _OPERATORS.get(type(operation), None)

            if function is None:
                raise ConditionError(f"Unsupported operator: {type(operation)}")
            
            try:
                comp = function(left, right)
            except (TypeError, ValueError) as e:
                raise ConditionError(f"Invalid comparison: {left!r} and {right!r}")
            
            if not comp:
                return False
            
            left = right
        
        return True
    
    # ...

    raise ConditionError(f"Unsupported expression element: {type(node).__name__}")

def evaluate_condition(
    expression: str
) -> bool:
    """
    Evaluate a conditional expression safely.

    Supports:
        ==, !=, <, <=, >, >=
        in, not in, and, or, not

    Args:
        expression (str): The expression to parse
    """
    try:
        tree = ast.parse(expression, mode="eval")

        result = _eval(tree.body)

        if not isinstance(result, bool):
            raise ConditionError("Condition expression must evaluate to bool.")
        
        return result
    
    except SyntaxError as e:
        raise ConditionError(f"Invalid condition syntax: {expression!r}") from e


def _resolve_conditional(
    data: dict[str, Any],
    variables: dict[str, str],
) -> Any:
    """Resolve a conditional YAML mapping.

    Expected structure:
        $when:
            condition: ...
            then: ...
            [else: ...]
    """

    specification = data["$when"]

    if not isinstance(specification, dict):
        raise ConditionError("'$when' must contain a dict.")
    
    # Check for unknown syntax
    allowed = { "condition", "then", "else" }
    unknown = set(specification) - allowed
    if unknown:
        raise ConditionError(f"Unknown '$when' properties: {unknown}")

    # Check for missing properties
    # else is optional
    if "condition" not in specification:
        raise ConditionError("Missing '$when.condition'.")
    
    if "then" not in specification:
        raise ConditionError("Missing '$when.then'.")
    
    # Interpolate variables in the condition expression.
    from builder.utils.data import interpolate

    expression = interpolate(
        value=specification["condition"],
        variables=variables,
    )

    if not isinstance(expression, str):
        raise ConditionError("Condition must be a string.")
    
    selected = (
        specification["then"]
        if evaluate_condition(expression)
        else specification.get("else", _MISSING)
    )

    # Resolve ordinary entries alongside $when
    siblings = {
        key: value
        for key, value in data.items()
        if key != "$when"
    }

    resolved_siblings = resolve_conditions(
        data=siblings,
        variables=variables
    )

    if selected is _MISSING:
        return resolved_siblings if siblings is _MISSING else _MISSING
    
    selected = resolve_conditions(
        data=selected,
        variables=variables,
    )

    # Conditional mapping can merge into its parent
    if siblings:
        if not isinstance(selected, dict):
            raise ConditionError("A conditional block with sibling entries must return a dict.")
        
        return {
            **resolved_siblings,
            **selected,
        }

    return selected

def _is_conditional(data: Any) -> bool:
    return (
        isinstance(data, dict)
        and "$when" in data
    )

def resolve_conditions(
    data: Any,
    variables: dict[str, str],
) -> Any:
    if isinstance(data, dict):
        if _is_conditional(data):
            return _resolve_conditional(
                data=data,
                variables=variables,
            )
        
        result = {}
        for key, value in data.items():
            resolved = resolve_conditions(
                data=value,
                variables=variables,
            )

            if resolved is _MISSING:
                continue

            result[key] = resolved
        
        return result

    if isinstance(data, list):
        result = []

        for item in data:
            resolved = resolve_conditions(
                data=item,
                variables=variables,
            )

            if resolved is _MISSING:
                continue

            result.append(resolved)
        
        return result


    return data