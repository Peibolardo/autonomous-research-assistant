import ast
import math
import operator
from collections.abc import Callable

"""
Evaluate real-valued arithmetic by walking Python's abstract syntax tree (AST).
Only the listed operators, functions, and constants are evaluated. The input
is parsed as an expression and is never executed as Python code.
"""
class ExpressionEvaluator:
    # Bound input size, tree complexity, and the magnitude of intermediate values.

    MAX_EXPRESSION_LENGTH = 500
    MAX_NODES = 100
    MAX_DEPTH = 20
    MAX_EXPONENT = 100
    MAX_VALUE = 1e100

    _BINARY_OPERATORS: dict[type[ast.operator], Callable[[float, float], float]] = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv,
        ast.Mod: operator.mod,
        ast.Pow: math.pow,
    }

    _UNARY_OPERATORS: dict[type[ast.unaryop], Callable[[float], float]] = {
        ast.UAdd: operator.pos,
        ast.USub: operator.neg,
    }

    _FUNCTIONS: dict[str, Callable[[float], float]] = {
        "sqrt": math.sqrt,
        "abs": abs,
        "log": math.log,
        "log10": math.log10,
        "exp": math.exp,
        "sin": math.sin,
        "cos": math.cos,
        "tan": math.tan,
    }

    _CONSTANTS: dict[str, float] = {"pi": math.pi, "e": math.e}

    """
    Trim and parse the input, check the tree limits, and return the result.
    Invalid syntax, unsupported expressions, and limit violations raise ValueError.
    Arithmetic errors such as division by zero and overflow propagate to the caller.
    """
    def evaluate(self, expression: str) -> float:
        expression = expression.strip()

        if not expression:
            raise ValueError("Expression cannot be empty")

        if len(expression) > self.MAX_EXPRESSION_LENGTH:
            raise ValueError("Expression is too long")

        try:
            tree = ast.parse(expression, mode="eval")
        except SyntaxError:
            raise ValueError("Invalid mathematical expression") from None

        self._check_tree_limits(tree)
        return self._evaluate_node(tree.body)

    """
    Walk the tree iteratively before evaluating it. The node limit counts the
    root and operator nodes. The depth limit uses the root as level one.
    """
    def _check_tree_limits(self, tree: ast.Expression) -> None:
        pending: list[tuple[ast.AST, int]] = [(tree, 1)]
        count = 0

        while pending:
            node, depth = pending.pop()
            count += 1

            if count > self.MAX_NODES:
                raise ValueError("Expression has too many AST nodes")

            if depth > self.MAX_DEPTH:
                raise ValueError("Expression is too deeply nested")

            pending.extend((child, depth + 1) for child in ast.iter_child_nodes(node))

    """
    Resolve a supported node and evaluate its operands recursively. Check the
    exponent before computing a power. Apply the finite-value and magnitude
    limits to every intermediate value and the final result.
    """
    def _evaluate_node(self, node: ast.expr) -> float:
        if isinstance(node, ast.Constant):
            value = node.value
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError("Only real numeric literals are supported")
            result = float(value)

        elif isinstance(node, ast.BinOp):
            operation = self._BINARY_OPERATORS.get(type(node.op))
            if operation is None:
                raise ValueError("Unsupported binary operator")

            left = self._evaluate_node(node.left)
            right = self._evaluate_node(node.right)

            if isinstance(node.op, ast.Pow) and abs(right) > self.MAX_EXPONENT:
                raise ValueError("Exponent exceeds limit")

            result = operation(left, right)

        elif isinstance(node, ast.UnaryOp):
            unary_operation = self._UNARY_OPERATORS.get(type(node.op))
            if unary_operation is None:
                raise ValueError("Unsupported unary operator")

            result = unary_operation(self._evaluate_node(node.operand))

        elif isinstance(node, ast.Call):
            result = self._evaluate_call(node)

        elif isinstance(node, ast.Name):
            constant = self._CONSTANTS.get(node.id)
            if constant is None:
                raise ValueError("Unknown mathematical constant")

            result = constant

        else:
            raise ValueError("Unsupported expression")

        if not math.isfinite(result):
            raise ValueError("Result must be finite")

        if abs(result) > self.MAX_VALUE:
            raise ValueError("Numerical value exceeds limit")

        return result

    """
    Resolve a function from the allowlist by its plain name. Require one
    positional argument. Validate and evaluate that argument before the call.
    """
    def _evaluate_call(self, node: ast.Call) -> float:
        if not isinstance(node.func, ast.Name):
            raise ValueError("Unsupported function call")

        function = self._FUNCTIONS.get(node.func.id)
        if function is None:
            raise ValueError("Unknown mathematical function")

        if len(node.args) != 1 or node.keywords or isinstance(node.args[0], ast.Starred):
            raise ValueError("Functions require one positional argument")

        return function(self._evaluate_node(node.args[0]))
