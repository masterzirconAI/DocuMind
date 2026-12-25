"""Restricted scripts for event rules — a small, safe language with a Python-like syntax.

Why not C# or full Python: a script written by a customer runs on servers shared by every organisation; arbitrary
code could read other customers' data or the server. This interpreter only evaluates a whitelist of syntax on a
copy of the document's data — no imports, no attributes beyond the listed helpers, no loops without a bound,
limited steps — and returns the changes, which the platform then applies with the usual checks.

Available in a script:
  title, type, status, tags (set), meta (dict of the document's metadata, by technical name), text (first 20 000
  characters of the OCR text), created (date), today()
  helpers: len, str, int, float, round, abs, min, max, lower, upper, strip, contains, startswith, endswith,
           regex(pattern, text) → first match or "", number(text) → float or None, days_between(d1, d2), add_days(d, n)
  effects: set meta["field"] = value ; tags.add("x") / tags.discard("x") ; title = "…" ; notify("message") ; stop()

Example:
  if meta.get("montant_ttc", 0) > 5000 and "urgent" not in tags:
      tags.add("validation-direction")
      notify("Facture > 5 000 € : " + title)
  meta["numero"] = regex(r"F-\\d{4}-\\d+", text)
"""
from __future__ import annotations

import ast
import re
from datetime import date, datetime, timedelta
from typing import Any

MAX_STEPS = 5000
MAX_LEN = 8000


class ScriptError(Exception):
    pass


class _Stop(Exception):
    pass


def _date(v: Any) -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def _number(v: Any) -> float | None:
    s = re.sub(r"[^\d,.\-]", "", str(v or ""))
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _regex(pattern: str, text: str) -> str:
    if len(pattern) > 200:
        raise ScriptError("Expression régulière trop longue")
    m = re.search(pattern, str(text or "")[:20000])
    return (m.group(1) if m.groups() else m.group(0)) if m else ""


SAFE_FUNCS = {
    "len": len, "str": str, "int": int, "float": float, "round": round, "abs": abs, "min": min, "max": max, "bool": bool,
    "lower": lambda s: str(s).lower(), "upper": lambda s: str(s).upper(), "strip": lambda s: str(s).strip(),
    "contains": lambda a, b: str(b).lower() in str(a).lower(), "startswith": lambda a, b: str(a).startswith(str(b)),
    "endswith": lambda a, b: str(a).endswith(str(b)), "regex": _regex, "number": _number,
    "days_between": lambda a, b: (_date(b) - _date(a)).days, "add_days": lambda d, n: (_date(d) + timedelta(days=int(n))).isoformat(),
    "today": lambda: date.today().isoformat(),
}
SAFE_METHODS = {"get", "add", "discard", "lower", "upper", "strip", "startswith", "endswith", "replace", "split", "keys", "values", "items"}
ALLOWED = (ast.Module, ast.Expr, ast.Assign, ast.AugAssign, ast.If, ast.For, ast.Compare, ast.BoolOp, ast.BinOp, ast.UnaryOp,
           ast.Constant, ast.Name, ast.Load, ast.Store, ast.Subscript, ast.Call, ast.Attribute, ast.List, ast.Tuple, ast.Dict,
           ast.And, ast.Or, ast.Not, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn, ast.Is, ast.IsNot,
           ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.FloorDiv, ast.USub, ast.UAdd, ast.IfExp, ast.Pass, ast.JoinedStr,
           ast.FormattedValue, ast.Slice, ast.keyword, ast.Break, ast.Continue)


def check(source: str) -> ast.Module:
    if len(source) > MAX_LEN:
        raise ScriptError("Script trop long (8 000 caractères au maximum)")
    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError as exc:
        raise ScriptError(f"Erreur de syntaxe ligne {exc.lineno} : {exc.msg}") from exc
    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED):
            raise ScriptError(f"Instruction non autorisée : {type(node).__name__}")
        if isinstance(node, ast.Attribute) and (node.attr.startswith("_") or node.attr not in SAFE_METHODS):
            raise ScriptError(f"Accès non autorisé : .{node.attr}")
        if isinstance(node, ast.Name) and node.id.startswith("__"):
            raise ScriptError("Nom non autorisé")
        if isinstance(node, ast.For) and not (isinstance(node.iter, ast.Call) or isinstance(node.iter, (ast.Name, ast.List, ast.Tuple))):
            raise ScriptError("Boucle non autorisée")
    return tree


class _Interp:
    def __init__(self, env: dict[str, Any]) -> None:
        self.env = env
        self.steps = 0
        self.notifications: list[str] = []

    def tick(self) -> None:
        self.steps += 1
        if self.steps > MAX_STEPS:
            raise ScriptError("Script trop long à exécuter (limite d'étapes atteinte)")

    def run(self, body: list[ast.stmt]) -> None:
        for st in body:
            self.stmt(st)

    def stmt(self, st: ast.stmt) -> None:
        self.tick()
        if isinstance(st, ast.Expr):
            self.expr(st.value)
        elif isinstance(st, ast.Assign):
            value = self.expr(st.value)
            for target in st.targets:
                self.assign(target, value)
        elif isinstance(st, ast.AugAssign):
            current = self.expr(ast.Name(id=st.target.id, ctx=ast.Load())) if isinstance(st.target, ast.Name) else self.expr(st.target)
            self.assign(st.target, self.binop(st.op, current, self.expr(st.value)))
        elif isinstance(st, ast.If):
            self.run(st.body if self.expr(st.test) else st.orelse)
        elif isinstance(st, ast.For):
            items = list(self.expr(st.iter))[:500]
            for item in items:
                self.assign(st.target, item)
                self.run(st.body)
        elif isinstance(st, ast.Pass):
            pass
        else:
            raise ScriptError(f"Instruction non autorisée : {type(st).__name__}")

    def assign(self, target: ast.expr, value: Any) -> None:
        if isinstance(target, ast.Name):
            if target.id in SAFE_FUNCS or target.id in ("meta", "tags"):
                raise ScriptError(f"« {target.id} » ne peut pas être remplacé")
            self.env[target.id] = value
        elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name) and target.value.id == "meta":
            self.env["meta"][str(self.expr(target.slice))[:80]] = value
        else:
            raise ScriptError("Affectation non autorisée (variables ou meta[\"champ\"] seulement)")

    def binop(self, op: ast.operator, a: Any, b: Any) -> Any:
        if isinstance(op, ast.Mult) and (isinstance(a, (str, list)) or isinstance(b, (str, list))):
            seq, n = (a, b) if isinstance(a, (str, list)) else (b, a)
            if not isinstance(n, int) or len(seq) * max(n, 0) > 20000:
                raise ScriptError("Répétition trop grande")
        if isinstance(op, ast.Add) and isinstance(a, (str, list)) and isinstance(b, (str, list)) and len(a) + len(b) > 20000:
            raise ScriptError("Texte trop long")
        ops = {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b, ast.Div: lambda: a / b,
               ast.Mod: lambda: a % b, ast.FloorDiv: lambda: a // b}
        result = ops[type(op)]()
        if isinstance(result, str) and len(result) > 20000:
            raise ScriptError("Texte trop long")
        return result

    def expr(self, e: ast.expr) -> Any:  # noqa: C901
        self.tick()
        if isinstance(e, ast.Constant):
            return e.value
        if isinstance(e, ast.Name):
            if e.id in self.env:
                return self.env[e.id]
            if e.id in SAFE_FUNCS:
                return SAFE_FUNCS[e.id]
            if e.id in ("True", "False", "None"):
                return {"True": True, "False": False, "None": None}[e.id]
            raise ScriptError(f"Nom inconnu : {e.id}")
        if isinstance(e, ast.BoolOp):
            vals = e.values
            if isinstance(e.op, ast.And):
                out: Any = True
                for v in vals:
                    out = self.expr(v)
                    if not out:
                        return out
                return out
            for v in vals:
                out = self.expr(v)
                if out:
                    return out
            return out
        if isinstance(e, ast.UnaryOp):
            v = self.expr(e.operand)
            return (not v) if isinstance(e.op, ast.Not) else (-v if isinstance(e.op, ast.USub) else +v)
        if isinstance(e, ast.BinOp):
            return self.binop(e.op, self.expr(e.left), self.expr(e.right))
        if isinstance(e, ast.Compare):
            left = self.expr(e.left)
            for op, comp in zip(e.ops, e.comparators, strict=False):
                right = self.expr(comp)
                ok = {ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b, ast.Lt: lambda a, b: a < b,
                      ast.LtE: lambda a, b: a <= b, ast.Gt: lambda a, b: a > b, ast.GtE: lambda a, b: a >= b,
                      ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b, ast.Is: lambda a, b: a is b,
                      ast.IsNot: lambda a, b: a is not b}[type(op)](left, right)
                if not ok:
                    return False
                left = right
            return True
        if isinstance(e, ast.IfExp):
            return self.expr(e.body) if self.expr(e.test) else self.expr(e.orelse)
        if isinstance(e, (ast.List, ast.Tuple)):
            return [self.expr(x) for x in e.elts]
        if isinstance(e, ast.Dict):
            return {self.expr(k): self.expr(v) for k, v in zip(e.keys, e.values, strict=False) if k is not None}
        if isinstance(e, ast.Subscript):
            base = self.expr(e.value)
            if isinstance(e.slice, ast.Slice):
                lo = self.expr(e.slice.lower) if e.slice.lower else None
                hi = self.expr(e.slice.upper) if e.slice.upper else None
                return base[lo:hi]
            key = self.expr(e.slice)
            return base.get(key) if isinstance(base, dict) else base[key]
        if isinstance(e, ast.JoinedStr):
            return "".join(str(self.expr(v.value)) if isinstance(v, ast.FormattedValue) else str(v.value) for v in e.values)
        if isinstance(e, ast.Call):
            args = [self.expr(a) for a in e.args]
            kwargs = {k.arg: self.expr(k.value) for k in e.keywords if k.arg}
            if isinstance(e.func, ast.Name) and e.func.id == "notify":
                self.notifications.append(str(args[0] if args else "")[:500])
                return None
            if isinstance(e.func, ast.Name) and e.func.id == "stop":
                raise _Stop
            if isinstance(e.func, ast.Attribute):
                obj = self.expr(e.func.value)
                if not isinstance(obj, (dict, set, str, list)):
                    raise ScriptError("Méthode non autorisée")
                if isinstance(obj, set) and e.func.attr == "add":
                    obj.add(str(args[0]).lower()[:80])
                    return None
                return getattr(obj, e.func.attr)(*args, **kwargs)
            fn = self.expr(e.func)
            if fn not in SAFE_FUNCS.values():
                raise ScriptError("Fonction non autorisée")
            return fn(*args, **kwargs)
        raise ScriptError(f"Expression non autorisée : {type(e).__name__}")


def execute(source: str, *, title: str, type_code: str | None, status: str, tags: set[str], meta: dict[str, Any],
            text: str, created: date) -> dict[str, Any]:
    """Run a script on a copy of the data; returns {"meta": changed fields, "tags_added", "tags_removed", "title", "notify"}."""
    tree = check(source)
    env: dict[str, Any] = {"title": title, "type": type_code, "status": status, "tags": set(tags), "meta": dict(meta),
                           "text": (text or "")[:20000], "created": created.isoformat()}
    interp = _Interp(env)
    try:
        interp.run(tree.body)
    except _Stop:
        pass
    except ScriptError:
        raise
    except Exception as exc:  # noqa: BLE001 - user script error, reported to the admin
        raise ScriptError(f"{type(exc).__name__} : {exc}") from exc
    changed = {k: v for k, v in env["meta"].items() if meta.get(k) != v}
    return {"meta": changed, "tags_added": sorted(env["tags"] - tags), "tags_removed": sorted(tags - env["tags"]),
            "title": env["title"] if env["title"] != title else None, "notify": interp.notifications}
