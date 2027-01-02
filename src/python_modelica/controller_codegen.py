"""Update the generated interface of controller.py without executing user code."""

import ast
import hashlib
from io import StringIO
import re
import tokenize

from .codegen import render_module
from .i18n import tr

_TAG = "  # 自動生成 "
_START = "# >>> 制御処理"
_END = "# <<< 制御処理"
_HINT = "# 出力変数に値を代入してください。前回の状態は self に保存できます。"
_OLD_HELP = '# 波形に残す数値は step の呼び出しごとに controller_log["変数名"] に代入してください。'
_HELP = (
    '# 波形に残す数値は controller["log"]["変数名"] に代入してください。',
    '# controller["simulation"]["end_flag"] = True で現在時刻までの結果を保存して終了します。',
)
_OLD_RESULT = 'controller = {"log": {}, "simulation": {"end_flag": False}}'
# Each generated assignment must fit on one line together with its tag.
_RESULT = 'controller = {"log": {}}'
_SIMULATION = 'controller["simulation"] = {"end_flag": False}'
_SYNC_LOG = 'controller["log"] = controller_log'


def _unsafe():
    return ValueError(tr("server.controllerUnknown"))


def _digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def _generated(statement):
    # A user may edit a default or return directly, leaving its comment in place.
    # Only replace lines whose original text still matches the tag.
    return statement + _TAG + _digest(statement)


def _processing(code):
    if not code:
        return [_START, _HINT, _END]
    body = code.removesuffix("\n")
    return [_START + _TAG + _digest(body), *body.split("\n"), _END]


def _start_marker(line):
    return line == _START or re.fullmatch(re.escape(_START + _TAG) + r"[0-9a-f]{12}", line)


def _editable_lines(block):
    body = block[1:-1]
    if block[0] == _START and body[:1] == [_HINT]:
        body = body[1:]
    return body if any(line.strip() for line in body) else []


def extract_controller_code(source: str) -> str:
    """Read the editable part of Controller.step without importing the project."""
    source = source.removeprefix("\ufeff").replace("\r\n", "\n")
    if "\r" in source:
        raise _unsafe()
    try:
        compile(source, "controller.py", "exec")
        step = _step(ast.parse(source, "controller.py"))
        lines = source.split("\n")
        indent = lines[step.body[0].lineno - 1][:step.body[0].col_offset]
        # Marker-like text in a multiline string is part of the user's code.
        markers = []
        for token in tokenize.generate_tokens(StringIO(source).readline):
            row, column = token.start
            if (token.type == tokenize.COMMENT and step.lineno < row <= step.end_lineno
                    and token.line[:column] == indent
                    and (_start_marker(token.string) or token.string == _END)):
                markers.append(row - 1)
    except (SyntaxError, tokenize.TokenError, RecursionError, OverflowError) as error:
        raise ValueError(tr("server.controllerSyntax")) from error
    if len(markers) != 2:
        raise _unsafe()
    start, end = markers
    block = [line.removeprefix(indent) for line in lines[start:end + 1]]
    if not _start_marker(block[0]) or block[-1] != _END:
        raise _unsafe()
    body = _editable_lines(block)
    # _processing consumes one terminal newline. Preserve intentional blank lines.
    return "\n".join(body) + ("\n" if body and not body[-1] else "")


def _replace_processing(lines, start, stop, indent, cr, processing):
    """Replace only an intact generated block between defaults and return."""
    if stop is None:
        raise ValueError(tr("server.controllerConflict"))
    block = [line.removesuffix(cr).removeprefix(indent)
             for line in lines[start:stop]]
    if len(block) < 2 or not _start_marker(block[0]) or block[-1] != _END:
        raise ValueError(tr("server.controllerConflict"))
    if block[1:] == processing[1:]:
        # Keep the exact whitespace of a matching body, including multiline strings.
        lines[start] = indent + processing[0] + cr
        return
    # An explicit export may have synchronized edits to a new, untagged
    # controller, or emptied an existing one. Refresh its generated marker.
    matches = _editable_lines(block) == _editable_lines(processing)
    expected = _START + _TAG + _digest("\n".join(block[1:-1]))
    if not matches and block != _processing(None) and block[0] != expected:
        raise ValueError(tr("server.controllerConflict"))
    lines[start:stop] = [(indent + line if line else "") +
                         cr for line in processing]


def _step(tree):
    owned = any(isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
                and node.value.value == "Python Modelica controller.py" for node in tree.body)
    classes = [node for node in tree.body if isinstance(node, ast.ClassDef)
               and node.name == "Controller"]
    if not owned or len(classes) != 1:
        raise _unsafe()
    methods = [node for node in classes[0].body
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "step"]
    if len(methods) != 1 or methods[0].decorator_list:
        raise _unsafe()
    return methods[0]


def _legacy_log(source, output):
    # Bind legacy references without changing user code or the JSON snippet's digest.
    if "controller_log" not in source:
        return source
    step = _step(ast.parse(source, "controller.py"))
    uses = [node for node in ast.walk(step) if isinstance(
        node, ast.Name) and node.id == "controller_log"]
    if not uses:
        return source
    lines = source.split("\n")
    # A legacy method can reassign the entire dictionary instead of adding keys.
    last = step.body[-1].lineno - 1
    if lines[last].strip() == output and any(isinstance(node.ctx, ast.Store) for node in uses):
        lines.insert(last, lines[last].replace(output, _generated(_SYNC_LOG)))
    init = _generated(_RESULT)
    alias = _generated('controller_log = controller["log"]')
    for node in step.body:
        index = node.lineno - 1
        if lines[index].strip() == init:
            lines.insert(index + 1, lines[index].replace(init, alias))
            break
    return "\n".join(lines)


def _update(source, arguments, defaults, output, processing):
    if "\r" in source.replace("\r\n", ""):
        raise _unsafe()
    step = _step(ast.parse(source, "controller.py"))
    # Splice complete source lines, never unparse the AST. Comments, helpers,
    # multiline strings and even the line endings of user code must survive.
    lines = source.split("\n")
    header = step.lineno - 1
    # Editors may wrap a long generated parameter list over multiple lines.
    signature = re.match(
        r"([ \t]+def step\()\s*self,\s*time(?:,\s*\w+)*,?\s*(\):[ \t]*(?:#[^\n]*)?\r?)(?=\n)",
        "\n".join(lines[header:step.body[0].lineno]))
    if not signature:
        raise _unsafe()
    body_start = step.lineno + signature[0].count("\n")
    indent = lines[step.body[0].lineno - 1][:step.body[0].col_offset]
    cr = "\r" if lines[header].endswith("\r") else ""
    marker = next((i for i in range(body_start, step.end_lineno)
                   if lines[i].strip().startswith(_START + _TAG)), None)
    remove = set()
    output_index = None
    for node in step.body:
        if not isinstance(node, (ast.Assign, ast.ImportFrom, ast.Return)):
            continue
        index = node.lineno - 1
        if marker is not None and marker < index < step.end_lineno - 1:
            continue
        text = lines[index].strip()
        if node.lineno != node.end_lineno:
            # autopep8 wrapped the old initializer just before "end_flag".
            # Remove both lines only if the original statement and tag match.
            if (node.end_lineno == node.lineno + 1
                    and text + lines[index + 1].strip() == _generated(_OLD_RESULT)):
                remove.update((index, index + 1))
            continue
        if _TAG not in text or text != _generated(text.partition(_TAG)[0]):
            continue
        if isinstance(node, (ast.Assign, ast.ImportFrom)):
            remove.add(index)
        elif node is step.body[-1]:
            output_index = index
            lines[index] = indent + output + cr
        else:
            raise _unsafe()
    # Remove the optional legacy assignment outside the editable block so
    # replacing a JSON snippet still checks exactly its original contents.
    if output_index is not None and lines[output_index - 1].strip() == _generated(_SYNC_LOG):
        output_index -= 1
        remove.discard(output_index)
        del lines[output_index]
    # The marker records which JSON snippet seeded this method. A routine save
    # preserves the local edits. A different snippet can replace only an intact
    # generated body, never a user's custom code or return.
    if (lines[marker].strip() if marker is not None else _START) != processing[0]:
        start = body_start
        while start in remove:
            start += 1
        _replace_processing(lines, start, output_index, indent, cr, processing)
    # An explicitly authored return belongs to the user. Supply a return only
    # when replacing the whole body also removed the original one.
    if not isinstance(step.body[-1], ast.Return):
        lines.insert(step.end_lineno, indent + output + cr)
    for index in sorted(remove, reverse=True):
        del lines[index]
    start = body_start
    if marker is None and ast.get_docstring(step) is not None:
        start = step.body[0].end_lineno
    lines[start:start] = [indent + line + cr for line in defaults]
    lines[header:body_start] = [signature[1] + arguments + signature[2]]
    if lines[header - 1].strip() == _OLD_HELP:
        prefix = lines[header - 1].split("#")[0]
        lines[header - 1:header] = [prefix + hint + cr for hint in _HELP]
    return "\n".join(lines)


def _interface(spec):
    """Expose nested signals by their complete path inside step()."""
    if not any("." in name for name in spec.paths):
        defaults = [f"{name} = {value!r}"
                    for name, value in zip(spec.writes, spec.defaults, strict=True)
                    if name not in spec.reads]
        return spec.reads, defaults, spec.writes

    arguments = [f"_read_{i}" if "." in name else name for i,
                 name in enumerate(spec.reads)]
    lines = ["from types import SimpleNamespace as _Group",
             "components = _Group()"]
    groups = set()
    for name in dict.fromkeys((*spec.reads, *spec.writes)):
        parent = "components"
        for part in spec.paths[name].split(".")[:-1]:
            parent += "." + part
            if parent not in groups:
                groups.add(parent)
                lines.append(f"{parent} = _Group()")
    for name, argument in zip(spec.reads, arguments, strict=True):
        lines.append(f"components.{spec.paths[name]} = {argument}")
    outputs = []
    for i, (name, default) in enumerate(zip(spec.writes, spec.defaults, strict=True)):
        field = "components." + spec.paths[name]
        root = "." not in name
        if name not in spec.reads:
            lines.append(f"{field} = " +
                         (f"{name} = " if root else "") + repr(default))
        if root:
            # Root signals can also be assigned by their component field.
            lines.append(f"_initial_{i} = {field}")
            outputs.append(f"({name} if {field} is _initial_{i} else {field})")
        else:
            outputs.append(field)
    return arguments, lines, outputs


def render_controller(spec, previous: str | None = None) -> str:
    reads, lines, writes = _interface(spec)
    arguments = ", ".join(("self", "time", *reads))
    defaults = [_generated(line) for line in (_RESULT, _SIMULATION, *lines)]
    output = _generated("return " + ", ".join(("controller", *writes)))
    processing = _processing(spec.code)
    try:
        if previous is None:
            source = render_module("controller.py", arguments=arguments, defaults=defaults,
                                   processing=processing, output=output, hints=_HELP)
            return _legacy_log(source, output)
        bom = "\ufeff" if previous.startswith("\ufeff") else ""
        source = previous.removeprefix(bom)
        compile(source, "controller.py", "exec")
        updated = _legacy_log(
            _update(source, arguments, defaults, output, processing), output)
        compile(updated, "controller.py", "exec")
    except (SyntaxError, RecursionError, OverflowError) as error:
        raise ValueError(tr("server.controllerSyntax")) from error
    return bom + updated
