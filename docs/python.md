# Prove a Python function

ProofKiwi translates the selected function body into a relation between its
arguments and return value. Z3 searches for an input satisfying the assumptions
and violating a guarantee. ProofKiwi parses the source without importing the
module or calling the target.

## A one-character change

```sh
proofkiwi prove examples/python/retry.py examples/python/retry.json --function present
proofkiwi prove examples/python/retry.py examples/python/retry.json --function remaining
proofkiwi prove examples/python/retry.py examples/python/retry.json --function off_by_one --json
```

The [first two bodies](../examples/python/retry.py) both verify. The third
returns true at equality, violating the [contract](../examples/python/retry.json).
The last command exits with code 1. Its witness has delay 360, TTL 360 and
result true. Check `results.membership.trace.return_line` for the source location.

## Write the contract

Use the existing single-contract JSON format. Declare each input under its
exact parameter name and add the reserved variable `result`. Inputs denote
values at function entry even if a local assignment later rebinds the name.

```json
{
  "name": "Retry window",
  "variables": {"delay": "int", "ttl": "int", "result": "bool"},
  "assumptions": {"valid_delay": "delay >= 0", "configured_ttl": "ttl == 360"},
  "guarantees": {"membership": "result == (delay < ttl)"}
}
```

Assumptions may mention only inputs. Each guarantee must mention the output.
The checker rejects contradictory assumptions. A tautological postcondition
can still pass. Review the assumptions and the strength of the claim.

## Accepted grammar

| Construct | Accepted subset |
|---|---|
| Selector | One top-level synchronous definition, or `Class.method` with a single plain `@staticmethod` or `@classmethod` marker and an unused class receiver |
| Signature | Fixed positional parameters, optionally annotated with bare `int` or `bool`. Contract types are mandatory. Exact built-in values only |
| Statements | Optional leading docstring, assignment to a single local name, `if` / `elif` / `else`, explicit value return |
| Expressions | Declared names, integer and boolean literals, parentheses, unary signs, addition, subtraction, restricted `*`, `//`, `%`, same-type conditional expressions (`x if flag else y`), boolean `and`, `or`, `not`, same-type equality and inequality, integer order and comparison chains |

Each condition must be boolean. Both operands of a boolean operation must
be boolean. Every syntactic path must return, with no reads before assignment.
Every branch is translated, including branches excluded by assumptions.
No truncation or loop unrolling is used. Unsupported syntax includes dynamic and external calls,
recursion, loops, floats, attributes, indexing, comprehensions, mutation of
objects, arbitrary decorators, exceptions, default parameters and generators.
Limits are 1 MiB of UTF-8 source, 1,024 AST nodes per target and 128 paths.
Use a Python interpreter that understands the syntax of the entire module.

## Local helpers

```sh
proofkiwi prove examples/python/delivery.py examples/python/delivery.json --function free_delivery --json
```

A call like `qualifies(net(subtotal, discount))` resolves to unique, synchronous
top-level definitions in the same file. Each positional argument is translated
in the caller's scope. ProofKiwi binds those values to fresh local environments,
checks annotations and merges all helper returns into conditional expressions.
The caller must meet its guarantee using the actual helper bodies. No separate
helper postcondition is assumed. Helpers may have unannotated parameters if
the caller supplies typed values.

Only direct positional calls are supported. Recursion, decorators on helpers,
keyword or unpacked arguments, ambiguous names and external calls are rejected.
The checker permits eight nested helper levels and 128 total expansions across
symbolic paths. It assumes ordinary lexical bindings, without runtime patching.
JSON contracts remain call-free. The optional `helpers` field lists transitive
dependencies. The witness trace reports statement branches and the return
line in the selected function. It does not trace helper internals.

## Integer arithmetic

Multiplication requires a signed integer literal on either side. For `//` and
`%`, the divisor must be a nonzero signed integer literal. Division rounds
down and the remainder takes the divisor's sign. For example, `5 // -2`
gives `-3` and `5 % -2` gives `-1`. The same rules apply to JSON expressions.
Both arms of a conditional expression must translate and have the same type.
Only statement-level branches appear in the branch trace.

Try the [billing example](../examples/python/rounding.py) against its
[minimum coverage guarantee](../examples/python/rounding.json).

## Interpretation and limits

The solver checks the disjunction of all path conditions paired with their
return equations. Paths are disjoint by construction. Refutations include
parameter values, the computed result and a trace of branch choices and
return location. Comparison lines are static locations within expressions
on that path. Short-circuiting may skip a subexpression at runtime.

The proof concerns the selected lexical body over mathematical integers and
booleans. It assumes arguments of the declared types. It does not follow
imports, dynamic dispatch, class construction, decorator execution, reassignment
of the function name, interpreter optimizations or operator overrides.
It makes no claim about the rest of the application. Use [review-python](github-actions.md#register-python-functions)
to check registered definitions in Git. Project audits cover their own models.
The solver timeout is per query. Use process limits for untrusted inputs.

See [compatibility and exit codes](compatibility.md) and the
[upstream source experiments](../benchmarks/README.md#python-source-experiments).
