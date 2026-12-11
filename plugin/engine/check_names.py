#!/usr/bin/env python3
"""
check_names.py - names a Python file uses but never defines (CH0003).

compile() catches a syntax error, not a name that is used and never defined:
that fails only when the line runs. CH0002's first dry-run died that way on
PLANS, a module constant lost when the script was built from an earlier one.

    python3 tools/check_names.py <file.py> [<file.py> ...]

Reports every name read at module scope, or as a global inside a function or
class, that the module never assigns, imports or defines and that is not a
builtin, with the lines that read it. Read-only. It cannot see names made at
run time (globals(), exec); no apply script uses either.

Exit 0 clean, 1 on an undefined name or a syntax error, 2 on usage.
"""
import ast
import builtins
import symtable
import sys

MODULE_NAMES = {"__file__", "__name__", "__doc__", "__spec__", "__loader__",
                "__package__", "__builtins__", "__path__", "__annotations__",
                "__dict__", "__cached__"}


def undefined(src, filename="<file>"):
    """{name: [line, ...]} for every name used but never defined."""
    top = symtable.symtable(src, filename, "exec")
    defined = set(dir(builtins)) | MODULE_NAMES
    for s in top.get_symbols():
        if s.is_assigned() or s.is_imported() or s.is_namespace():
            defined.add(s.get_name())
    used = set()

    def walk(t, is_module):
        for s in t.get_symbols():
            if is_module:
                if s.is_referenced():
                    used.add(s.get_name())
            elif s.is_global():
                if s.is_referenced():
                    used.add(s.get_name())
                if s.is_declared_global() and s.is_assigned():
                    defined.add(s.get_name())
        for child in t.get_children():
            walk(child, False)

    walk(top, True)
    missing = sorted(used - defined)
    lines = {}
    for node in ast.walk(ast.parse(src, filename)):
        if (isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
                and node.id in missing):
            lines.setdefault(node.id, []).append(node.lineno)
    return {name: sorted(set(lines.get(name, []))) for name in missing}


def main():
    files = sys.argv[1:]
    if not files:
        from kitconfig import command  # sdlc-kit #21: the command as the project types it
        print(f"  usage: {command('check_names')} <file.py> [...]")
        return 2
    rc = 0
    for f in files:
        try:
            with open(f, encoding="utf-8") as fh:
                src = fh.read()
            found = undefined(src, f)
        except SyntaxError as e:
            print(f"  {f}:{e.lineno}: syntax error: {e.msg}")
            rc = 1
            continue
        except OSError as e:
            print(f"  {f}: cannot read: {e}")
            rc = 1
            continue
        if not found:
            print(f"  {f}: no undefined names.")
            continue
        rc = 1
        for name, at in found.items():
            where = ", ".join(str(n) for n in at) or "?"
            print(f"  {f}:{where}: {name} is used but never defined")
    return rc


if __name__ == "__main__":
    sys.exit(main())
