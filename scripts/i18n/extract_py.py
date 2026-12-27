"""The texts of the Python files on stdin that can reach a player, as [[file, text]], with each
f-string expression as \\ue000<n>\\ue001 (extract.js reads them)."""
import ast
import json
import re
import sys

SKIP_CALLS = re.compile(r"(^|\.)(debug|info|warning|error|exception|getLogger|print|compile|match|search|sub|fullmatch|findall|split|"
                        r"startswith|endswith|text|execute|get|pop|setdefault|getenv|Column|Index|ForeignKey|relationship|strftime|"
                        r"strptime|add_argument|include_router|join|replace|getattr|setattr|hasattr|encode|decode|isoformat)$")
KEEP_ARGS = re.compile(r"(^|\.)(get|join|setdefault|pop|replace)$")      # their other arguments may hold texts


def name(f):
    return f"{name(f.value)}.{f.attr}" if isinstance(f, ast.Attribute) else getattr(f, "id", "")


class V(ast.NodeVisitor):
    def __init__(self, path, out):
        self.path, self.out = path, out

    def emit(self, s):
        if re.search(r"[A-Za-z]{2}", s):
            self.out.append([self.path, s])

    def body(self, node):
        b = node.body
        if b and isinstance(b[0], ast.Expr) and isinstance(b[0].value, ast.Constant):
            b = b[1:]
        for d in getattr(node, "decorator_list", []):
            if isinstance(d, ast.Call):
                for k in d.keywords:
                    pass
        for x in b:
            self.visit(x)

    visit_Module = visit_FunctionDef = visit_AsyncFunctionDef = visit_ClassDef = body

    def visit_Compare(self, n):
        for x in [n.left] + n.comparators:
            if not isinstance(x, (ast.Constant, ast.Tuple, ast.Set, ast.List)):
                self.visit(x)

    def visit_Subscript(self, n):
        self.visit(n.value)
        for c in ast.walk(n.slice):      # can[roll(1, "TM 14 which ally ...")[0] - 1]: what the roll is for
            if isinstance(c, ast.Call) and re.search(r"(^|\.)(roll|dice|die)$", name(c.func)):
                self.visit(c)

    def visit_Dict(self, n):
        for v in n.values:
            if v is not None:
                self.visit(v)

    def visit_Call(self, n):
        f = name(n.func)
        if isinstance(n.func, ast.Attribute):
            self.visit(n.func.value)
        if SKIP_CALLS.search(f) and not (f.endswith(".error") and "HTTP" in f):
            if KEEP_ARGS.search(f):
                for a in n.args[(0 if f.endswith("join") else 1):]:
                    self.visit(a)
            return
        for a in n.args:
            self.visit(a)
        for k in n.keywords:
            self.visit(k.value)

    def flat(self, n):
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
            return self.flat(n.left) + self.flat(n.right)
        return [n]

    def chosen(self, n):
        """{'marked' if on else 'cleared'}: words the sentence chooses from (\ue005 before each)."""
        if isinstance(n, ast.IfExp):
            for b in (n.body, n.orelse):
                if isinstance(b, ast.Constant) and isinstance(b.value, str):
                    self.out.append([self.path, "\ue005" + b.value])
                else:
                    self.chosen(b)

    def lit(self, n, c):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            return n.value
        if isinstance(n, ast.JoinedStr):
            return "".join(self.lit(v, c) for v in n.values)
        self.chosen(n.value if isinstance(n, ast.FormattedValue) else n)
        self.visit(n.value if isinstance(n, ast.FormattedValue) else n)
        c[0] += 1
        return f"\ue000{c[0] - 1}\ue001"

    def visit_BinOp(self, n):
        p = self.flat(n)
        if any(isinstance(x, ast.JoinedStr) or isinstance(x, ast.Constant) and isinstance(x.value, str) for x in p):
            c = [0]
            self.emit("".join(self.lit(x, c) for x in p))
        elif isinstance(n.op, ast.Mod) and isinstance(n.left, ast.Constant) and isinstance(n.left.value, str):
            i = iter(range(99))
            self.emit(re.sub(r"%[-\d.]*[sdf]", lambda m: f"\ue000{next(i)}\ue001", n.left.value))
            self.visit(n.right)
        else:
            self.generic_visit(n)

    def visit_JoinedStr(self, n):
        self.emit(self.lit(n, [0]))

    def visit_Constant(self, n):
        if isinstance(n.value, str):
            self.emit(n.value)


out = []
for p in sys.stdin.read().split("\n"):
    if p:
        V(p, out).visit(ast.parse(open(p, encoding="utf-8").read()))
json.dump(out, sys.stdout)
