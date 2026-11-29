#!/usr/bin/env python3
class AUCodeInterpreter:
    """Sandboxed Python code execution, plotting, CSV analysis, and math evaluation engine for AU."""

    _ALLOWED_MODULES = frozenset({
        "math",
        "statistics",
        "csv",
        "json",
        "datetime",
        "collections",
        "itertools",
        "functools",
        "re",
        "os.path",
    })

    def __init__(self, db_path=None, output_dir=None, timeout=30):
        """Initialize the code interpreter, database persistence, and output directories."""
        import os

        self.timeout = int(timeout) if timeout else 30
        self.db_path = os.path.expanduser(db_path or "~/.offline-ai/code_interpreter.db")
        self.visuals_dir = os.path.expanduser(output_dir or "~/Documents/AU_Notes/Visuals")

        db_dir = os.path.dirname(self.db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
        os.makedirs(self.visuals_dir, exist_ok=True)

        self._init_db()

    def _init_db(self):
        """Initialize SQLite tables for persisting execution history."""
        import sqlite3

        conn = sqlite3.connect(self.db_path)
        try:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS executions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        method TEXT NOT NULL,
                        input_text TEXT NOT NULL,
                        success INTEGER NOT NULL,
                        output_json TEXT NOT NULL,
                        execution_time REAL NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
        finally:
            conn.close()

    def _log_execution(self, method, input_text, success, output, execution_time=0.0):
        """Persist an execution record to the SQLite database."""
        import datetime
        import json
        import sqlite3

        conn = sqlite3.connect(self.db_path)
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO executions (method, input_text, success, output_json, execution_time, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        method,
                        input_text,
                        1 if success else 0,
                        json.dumps(output, default=str),
                        float(execution_time),
                        datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    ),
                )
        finally:
            conn.close()

    def _query_brain(self, prompt, model="au-assistant:latest"):
        import urllib.request, json
        try:
            data = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode()
            req = urllib.request.Request("http://localhost:11434/api/generate", data=data,
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode()).get("response", "")
        except:
            return "Brain unavailable"

    def _validate_ast(self, code, extra_allowed_prefixes=()):
        """Validate Python source AST for syntax, allowed imports, and unsafe constructs."""
        import ast

        tree = ast.parse(code, mode="exec")
        allowed = self._ALLOWED_MODULES

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    name = alias.name
                    if name not in allowed and not any(
                        name == p or name.startswith(p + ".") for p in extra_allowed_prefixes
                    ):
                        raise ImportError(f"Import of module '{name}' is not allowed")
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if node.level and node.level > 0:
                    raise ImportError("Relative imports are not allowed")
                if mod == "os" and all(alias.name == "path" for alias in node.names):
                    continue
                if mod not in allowed and not any(
                    mod == p or mod.startswith(p + ".") for p in extra_allowed_prefixes
                ):
                    raise ImportError(f"Import from module '{mod}' is not allowed")
            elif isinstance(node, ast.Attribute):
                if node.attr.startswith("__") and node.attr.endswith("__"):
                    raise PermissionError(f"Access to dunder attribute '{node.attr}' is not allowed")
            elif isinstance(node, ast.Name):
                if node.id in {"__builtins__", "__loader__", "__spec__", "__import__", "eval", "exec", "compile", "open"}:
                    raise PermissionError(f"Use of '{node.id}' is not allowed")

        return tree

    def _build_runner_script(self, allow_matplotlib=False):
        """Return the Python source of the sandboxed subprocess runner script."""
        allowed_repr = repr(sorted(self._ALLOWED_MODULES))
        allow_mpl_repr = repr(bool(allow_matplotlib))
        return f'''
import ast
import builtins
import json
import os
import posixpath
import sys
import traceback
import types

ALLOWED_MODULES = frozenset({allowed_repr})
ALLOW_MATPLOTLIB = {allow_mpl_repr}


def _is_allowed_module(name):
    if name in ALLOWED_MODULES:
        return True
    if ALLOW_MATPLOTLIB and (name == "matplotlib" or name.startswith("matplotlib.")):
        return True
    return False


def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    if level and level > 0:
        raise ImportError("Relative imports are not allowed")
    from_tuple = tuple(fromlist) if fromlist else ()
    if name == "os.path":
        if from_tuple:
            return posixpath
        proxy = types.ModuleType("os")
        proxy.path = posixpath
        return proxy
    if name == "os" and from_tuple == ("path",):
        proxy = types.ModuleType("os")
        proxy.path = posixpath
        return proxy
    if not _is_allowed_module(name):
        raise ImportError(f"Import of module '{{name}}' is not allowed")
    return builtins.__import__(name, globals, locals, fromlist, level)


def _make_safe_builtins():
    allowed_names = (
        "abs", "all", "any", "ascii", "bin", "bool", "bytearray", "bytes",
        "callable", "chr", "complex", "dict", "divmod", "enumerate", "filter",
        "float", "format", "frozenset", "hash", "hex", "int", "isinstance",
        "issubclass", "iter", "len", "list", "map", "max", "min", "next",
        "object", "oct", "ord", "pow", "print", "range", "repr", "reversed",
        "round", "set", "slice", "sorted", "str", "sum", "tuple", "type", "zip",
        "Exception", "ValueError", "TypeError", "KeyError", "IndexError",
        "ZeroDivisionError", "RuntimeError", "StopIteration", "AttributeError",
        "ImportError", "ArithmeticError", "LookupError", "AssertionError",
        "NameError", "SyntaxError", "PermissionError", "OverflowError",
    )
    safe = {{name: getattr(builtins, name) for name in allowed_names}}
    safe["__import__"] = _safe_import
    safe["__build_class__"] = builtins.__build_class__
    return safe


def _validate_ast(code):
    tree = ast.parse(code, mode="exec")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if not _is_allowed_module(alias.name):
                    raise ImportError(f"Import of module '{{alias.name}}' is not allowed")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level and node.level > 0:
                raise ImportError("Relative imports are not allowed")
            if mod == "os" and all(alias.name == "path" for alias in node.names):
                continue
            if not _is_allowed_module(mod):
                raise ImportError(f"Import from module '{{mod}}' is not allowed")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr.endswith("__"):
                raise PermissionError(f"Access to dunder attribute '{{node.attr}}' is not allowed")
        elif isinstance(node, ast.Name):
            if node.id in {{"__builtins__", "__loader__", "__spec__", "__import__", "eval", "exec", "compile", "open"}}:
                raise PermissionError(f"Use of '{{node.id}}' is not allowed")
    return tree


def main():
    payload_path = sys.argv[1]
    meta_path = sys.argv[2]
    with open(payload_path, "r", encoding="utf-8") as f:
        payload = json.load(f)

    code = payload["code"]
    image_path = payload.get("image_path", "")
    title = payload.get("title", "")

    meta = {{"success": False, "return_value": ""}}
    try:
        tree = _validate_ast(code)
        exec_globals = {{
            "__builtins__": _make_safe_builtins(),
            "__name__": "__main__",
        }}

        if ALLOW_MATPLOTLIB:
            try:
                import matplotlib
                matplotlib.use("Agg")
                import matplotlib.pyplot as plt
                plt.show = lambda *args, **kwargs: None
                exec_globals["matplotlib"] = matplotlib
                exec_globals["plt"] = plt
            except ImportError:
                from PIL import Image, ImageDraw
                class _ShimFig:
                    def __init__(self, plt_ref):
                        self._plt = plt_ref
                        self._suptitle = ""
                    def get_axes(self):
                        return [self._plt]
                    def suptitle(self, t):
                        self._suptitle = str(t)
                    def savefig(self, out_path, dpi=150, bbox_inches="tight"):
                        self._plt._render_png(out_path, title_override=self._suptitle)
                class _PILPyplotShim:
                    def __init__(self):
                        self._series = []
                        self._bars = []
                        self._scatters = []
                        self._hists = []
                        self._title = ""
                        self._xlabel = ""
                        self._ylabel = ""
                        self._fig = _ShimFig(self)
                    def figure(self, *args, **kwargs):
                        return self._fig
                    def gcf(self):
                        return self._fig
                    def close(self, *args, **kwargs):
                        pass
                    def show(self, *args, **kwargs):
                        pass
                    def grid(self, *args, **kwargs):
                        pass
                    def legend(self, *args, **kwargs):
                        pass
                    def get_title(self):
                        return self._title
                    def set_title(self, t):
                        self._title = str(t)
                    def title(self, t, *args, **kwargs):
                        self._title = str(t)
                    def xlabel(self, s, *args, **kwargs):
                        self._xlabel = str(s)
                    def ylabel(self, s, *args, **kwargs):
                        self._ylabel = str(s)
                    def plot(self, x, y=None, *args, **kwargs):
                        if y is None:
                            y = x
                            x = list(range(len(y)))
                        self._series.append(([float(v) for v in x], [float(v) for v in y]))
                    def bar(self, x, height, *args, **kwargs):
                        self._bars.append(([str(v) for v in x], [float(v) for v in height]))
                    def scatter(self, x, y, *args, **kwargs):
                        self._scatters.append(([float(v) for v in x], [float(v) for v in y]))
                    def hist(self, data, bins=10, *args, **kwargs):
                        vals = sorted(float(v) for v in data)
                        if not vals:
                            return
                        lo, hi = vals[0], vals[-1]
                        if hi == lo:
                            hi = lo + 1.0
                        step = (hi - lo) / max(1, int(bins))
                        counts = [0] * max(1, int(bins))
                        for v in vals:
                            idx = min(len(counts) - 1, int((v - lo) / step))
                            counts[idx] += 1
                        labels = [f"{{lo + i * step:.1f}}" for i in range(len(counts))]
                        self._bars.append((labels, [float(c) for c in counts]))
                    def savefig(self, out_path, dpi=150, bbox_inches="tight"):
                        self._render_png(out_path)
                    def _render_png(self, out_path, title_override=""):
                        w, h = 900, 560
                        pad_l, pad_r, pad_t, pad_b = 80, 40, 60, 70
                        img = Image.new("RGB", (w, h), (22, 26, 38))
                        draw = ImageDraw.Draw(img)
                        ttl = self._title or title_override or "AU Plot"
                        draw.text((pad_l, 20), ttl, fill=(240, 244, 255))
                        if self._xlabel:
                            draw.text((w // 2 - 40, h - 25), self._xlabel, fill=(180, 190, 210))
                        if self._ylabel:
                            draw.text((12, h // 2), self._ylabel, fill=(180, 190, 210))
                        pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
                        draw.rectangle([pad_l, pad_t, w - pad_r, h - pad_b], outline=(80, 95, 130), width=2)
                        palette = [(54, 162, 235), (255, 99, 132), (75, 192, 192), (255, 206, 86)]
                        if self._bars:
                            labels, heights = self._bars[0]
                            mx = max(heights) if heights else 1.0
                            mx = mx if mx > 0 else 1.0
                            n = max(1, len(heights))
                            bw = max(8, int(pw / n * 0.65))
                            slot = pw / n
                            for i, val in enumerate(heights):
                                x0 = int(pad_l + i * slot + (slot - bw) / 2)
                                bh = int((val / mx) * (ph - 20))
                                y0 = (h - pad_b) - bh
                                draw.rectangle([x0, y0, x0 + bw, h - pad_b], fill=palette[i % len(palette)])
                                if i < len(labels):
                                    draw.text((x0, h - pad_b + 8), str(labels[i])[:10], fill=(200, 210, 230))
                        pts_x = [v for xs, _ in (self._series + self._scatters) for v in xs]
                        pts_y = [v for _, ys in (self._series + self._scatters) for v in ys]
                        if pts_x and pts_y:
                            xmin, xmax = min(pts_x), max(pts_x)
                            ymin, ymax = min(pts_y), max(pts_y)
                            xr = (xmax - xmin) or 1.0
                            yr = (ymax - ymin) or 1.0
                            for s_idx, (xs, ys) in enumerate(self._series):
                                col = palette[s_idx % len(palette)]
                                mapped = [
                                    (int(pad_l + 15 + ((x - xmin) / xr) * (pw - 30)),
                                     int(h - pad_b - 15 - ((y - ymin) / yr) * (ph - 30)))
                                    for x, y in zip(xs, ys)
                                ]
                                for a, b in zip(mapped, mapped[1:]):
                                    draw.line([a, b], fill=col, width=3)
                                for px, py in mapped:
                                    draw.ellipse([px - 4, py - 4, px + 4, py + 4], fill=col)
                            for s_idx, (xs, ys) in enumerate(self._scatters):
                                col = palette[(s_idx + 1) % len(palette)]
                                for x, y in zip(xs, ys):
                                    px = int(pad_l + 15 + ((x - xmin) / xr) * (pw - 30))
                                    py = int(h - pad_b - 15 - ((y - ymin) / yr) * (ph - 30))
                                    draw.ellipse([px - 5, py - 5, px + 5, py + 5], fill=col)
                        img.save(out_path, "PNG")
                plt = _PILPyplotShim()
                mpl_mod = types.ModuleType("matplotlib")
                mpl_mod.use = lambda *args, **kwargs: None
                mpl_mod.pyplot = plt
                sys.modules["matplotlib"] = mpl_mod
                sys.modules["matplotlib.pyplot"] = plt
                exec_globals["matplotlib"] = mpl_mod
                exec_globals["plt"] = plt

        if not ALLOW_MATPLOTLIB and tree.body and isinstance(tree.body[-1], ast.Expr):
            last_expr = tree.body.pop()
            if tree.body:
                exec(compile(tree, "<sandbox>", "exec"), exec_globals)
            expr_tree = ast.Expression(body=last_expr.value)
            ast.fix_missing_locations(expr_tree)
            val = eval(compile(expr_tree, "<sandbox>", "eval"), exec_globals)
            if val is not None:
                meta["return_value"] = str(val)
        else:
            exec(compile(tree, "<sandbox>", "exec"), exec_globals)

        if ALLOW_MATPLOTLIB and image_path:
            import matplotlib.pyplot as plt
            fig = plt.gcf()
            if title:
                axes = fig.get_axes()
                if axes:
                    if not axes[0].get_title():
                        axes[0].set_title(title)
                elif not getattr(fig, "_suptitle", None):
                    fig.suptitle(title)
            fig.savefig(image_path, dpi=150, bbox_inches="tight")
            plt.close("all")

        meta["success"] = True
    except Exception:
        traceback.print_exc(file=sys.stderr)
        meta["success"] = False

    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f)


if __name__ == "__main__":
    main()
'''

    def execute(self, code: str) -> dict:
        """Run Python code in a sandboxed subprocess with a 30s timeout and capture output."""
        import json
        import os
        import subprocess
        import sys
        import tempfile
        import time

        start_time = time.monotonic()

        if not isinstance(code, str) or not code.strip():
            result = {
                "success": False,
                "stdout": "",
                "stderr": "No code provided",
                "return_value": "",
                "execution_time": 0.0,
            }
            self._log_execution("execute", str(code), False, result, 0.0)
            return result

        try:
            self._validate_ast(code)
        except Exception as exc:
            elapsed = round(time.monotonic() - start_time, 6)
            result = {
                "success": False,
                "stdout": "",
                "stderr": f"{type(exc).__name__}: {exc}",
                "return_value": "",
                "execution_time": elapsed,
            }
            self._log_execution("execute", code, False, result, elapsed)
            return result

        with tempfile.TemporaryDirectory() as tmp_dir:
            runner_path = os.path.join(tmp_dir, "runner.py")
            payload_path = os.path.join(tmp_dir, "payload.json")
            meta_path = os.path.join(tmp_dir, "meta.json")

            with open(runner_path, "w", encoding="utf-8") as f:
                f.write(self._build_runner_script(allow_matplotlib=False))
            with open(payload_path, "w", encoding="utf-8") as f:
                json.dump({"code": code}, f)

            try:
                proc = subprocess.run(
                    [sys.executable, "-I", runner_path, payload_path, meta_path],
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                    cwd=tmp_dir,
                )
                elapsed = round(time.monotonic() - start_time, 6)
                meta = {"success": False, "return_value": ""}
                if os.path.exists(meta_path):
                    with open(meta_path, "r", encoding="utf-8") as f:
                        meta = json.load(f)

                success = bool(proc.returncode == 0 and meta.get("success", False))
                result = {
                    "success": success,
                    "stdout": proc.stdout,
                    "stderr": proc.stderr,
                    "return_value": str(meta.get("return_value", "")),
                    "execution_time": elapsed,
                }
            except subprocess.TimeoutExpired as exc:
                elapsed = round(time.monotonic() - start_time, 6)
                stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
                stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
                timeout_msg = f"TimeoutExpired: Execution exceeded {self.timeout}s limit"
                combined_stderr = f"{stderr}\n{timeout_msg}".strip() if stderr else timeout_msg
                result = {
                    "success": False,
                    "stdout": stdout,
                    "stderr": combined_stderr,
                    "return_value": "",
                    "execution_time": elapsed,
                }

        self._log_execution("execute", code, result["success"], result, result["execution_time"])
        return result

    def plot(self, code: str, title: str = "") -> dict:
        """Execute matplotlib-generating code in a subprocess and save a PNG plot."""
        import datetime
        import json
        import os
        import subprocess
        import sys
        import tempfile
        import time

        start_time = time.monotonic()

        if not isinstance(code, str) or not code.strip():
            result = {"success": False, "image_path": "", "stdout": ""}
            self._log_execution("plot", str(code), False, result, 0.0)
            return result

        try:
            self._validate_ast(code, extra_allowed_prefixes=("matplotlib",))
        except Exception as exc:
            elapsed = round(time.monotonic() - start_time, 6)
            result = {"success": False, "image_path": "", "stdout": f"{type(exc).__name__}: {exc}"}
            self._log_execution("plot", code, False, result, elapsed)
            return result

        os.makedirs(self.visuals_dir, exist_ok=True)
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        image_path = os.path.join(self.visuals_dir, f"Plot_{timestamp}.png")

        with tempfile.TemporaryDirectory() as tmp_dir:
            runner_path = os.path.join(tmp_dir, "plot_runner.py")
            payload_path = os.path.join(tmp_dir, "payload.json")
            meta_path = os.path.join(tmp_dir, "meta.json")

            with open(runner_path, "w", encoding="utf-8") as f:
                f.write(self._build_runner_script(allow_matplotlib=True))
            with open(payload_path, "w", encoding="utf-8") as f:
                json.dump({"code": code, "image_path": image_path, "title": title or ""}, f)

            try:
                proc = subprocess.run(
                    [sys.executable, runner_path, payload_path, meta_path],
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                    cwd=tmp_dir,
                )
                elapsed = round(time.monotonic() - start_time, 6)
                meta = {"success": False}
                if os.path.exists(meta_path):
                    with open(meta_path, "r", encoding="utf-8") as f:
                        meta = json.load(f)

                file_saved = os.path.isfile(image_path) and os.path.getsize(image_path) > 0
                success = bool(proc.returncode == 0 and meta.get("success", False) and file_saved)
                if not success and os.path.exists(image_path):
                    try:
                        os.remove(image_path)
                    except OSError:
                        pass

                stdout = proc.stdout
                if not success and not stdout and proc.stderr:
                    stdout = proc.stderr.strip()

                result = {
                    "success": success,
                    "image_path": image_path if success else "",
                    "stdout": stdout,
                }
                log_payload = dict(result)
                if proc.stderr:
                    log_payload["stderr"] = proc.stderr
            except subprocess.TimeoutExpired as exc:
                elapsed = round(time.monotonic() - start_time, 6)
                stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
                result = {
                    "success": False,
                    "image_path": "",
                    "stdout": stdout or f"TimeoutExpired: Plot execution exceeded {self.timeout}s limit",
                }
                log_payload = dict(result)

        self._log_execution("plot", code, result["success"], log_payload, elapsed)
        return result

    def analyze_csv(self, path: str, query: str = "") -> dict:
        """Read a CSV file, compute summary statistics, and optionally answer a query via Ollama."""
        import csv
        import json
        import os
        import statistics
        import time

        start_time = time.monotonic()
        resolved_path = os.path.expanduser(path)

        if not os.path.isfile(resolved_path):
            elapsed = round(time.monotonic() - start_time, 6)
            result = {
                "success": False,
                "summary": f"File not found: {resolved_path}",
                "stats": {},
                "columns": [],
                "row_count": 0,
            }
            self._log_execution("analyze_csv", path, False, result, elapsed)
            return result

        rows = []
        columns = []
        encoding_used = "utf-8-sig"
        for enc in ("utf-8-sig", "latin-1"):
            try:
                with open(resolved_path, "r", encoding=enc, newline="") as f:
                    reader = csv.reader(f)
                    columns = next(reader, [])
                    rows = list(reader)
                encoding_used = enc
                break
            except UnicodeDecodeError:
                if enc == "latin-1":
                    elapsed = round(time.monotonic() - start_time, 6)
                    result = {
                        "success": False,
                        "summary": "Unable to decode CSV file",
                        "stats": {},
                        "columns": [],
                        "row_count": 0,
                    }
                    self._log_execution("analyze_csv", path, False, result, elapsed)
                    return result
            except Exception as exc:
                elapsed = round(time.monotonic() - start_time, 6)
                result = {
                    "success": False,
                    "summary": f"Failed to read CSV: {exc}",
                    "stats": {},
                    "columns": [],
                    "row_count": 0,
                }
                self._log_execution("analyze_csv", path, False, result, elapsed)
                return result

        if not columns:
            elapsed = round(time.monotonic() - start_time, 6)
            result = {
                "success": False,
                "summary": "CSV file is empty",
                "stats": {},
                "columns": [],
                "row_count": 0,
            }
            self._log_execution("analyze_csv", path, False, result, elapsed)
            return result

        row_count = len(rows)
        stats = {}
        summary_lines = [
            f"CSV: {os.path.basename(resolved_path)} ({row_count} rows, {len(columns)} columns, encoding={encoding_used})",
            f"Columns: {', '.join(columns)}",
        ]

        for idx, col in enumerate(columns):
            raw_vals = [
                row[idx].strip()
                for row in rows
                if idx < len(row) and row[idx].strip() != ""
            ]
            if not raw_vals:
                stats[col] = {
                    "count": 0,
                    "mean": None,
                    "median": None,
                    "mode": None,
                    "min": None,
                    "max": None,
                    "std": None,
                }
                summary_lines.append(f"- {col}: empty (count=0)")
                continue

            numeric_vals = []
            is_numeric = True
            for val in raw_vals:
                try:
                    num = float(val)
                    if num != num:
                        is_numeric = False
                        break
                    numeric_vals.append(num)
                except ValueError:
                    is_numeric = False
                    break

            if is_numeric and numeric_vals:
                count_val = len(numeric_vals)
                mean_val = round(statistics.mean(numeric_vals), 6)
                median_val = round(statistics.median(numeric_vals), 6)
                try:
                    mode_val = statistics.mode(numeric_vals)
                except statistics.StatisticsError:
                    mode_val = numeric_vals[0]
                min_val = min(numeric_vals)
                max_val = max(numeric_vals)
                std_val = round(statistics.stdev(numeric_vals), 6) if count_val >= 2 else 0.0

                stats[col] = {
                    "count": count_val,
                    "mean": mean_val,
                    "median": median_val,
                    "mode": mode_val,
                    "min": min_val,
                    "max": max_val,
                    "std": std_val,
                }
                summary_lines.append(
                    f"- {col}: count={count_val}, mean={mean_val}, median={median_val}, "
                    f"mode={mode_val}, min={min_val}, max={max_val}, std={std_val}"
                )
            else:
                count_val = len(raw_vals)
                try:
                    mode_val = statistics.mode(raw_vals)
                except statistics.StatisticsError:
                    mode_val = raw_vals[0]
                min_val = min(raw_vals)
                max_val = max(raw_vals)
                stats[col] = {
                    "count": count_val,
                    "mean": None,
                    "median": None,
                    "mode": mode_val,
                    "min": min_val,
                    "max": max_val,
                    "std": None,
                }
                summary_lines.append(
                    f"- {col}: count={count_val}, mode={mode_val}, unique={len(set(raw_vals))}"
                )

        summary = "\n".join(summary_lines)
        if query and query.strip():
            sample_rows = rows[:5]
            prompt = (
                f"Analyze this CSV dataset and answer the user's question.\n"
                f"Columns: {json.dumps(columns)}\n"
                f"Row count: {row_count}\n"
                f"Stats: {json.dumps(stats)}\n"
                f"Sample rows: {json.dumps(sample_rows)}\n"
                f"Question: {query.strip()}"
            )
            brain_response = self._query_brain(prompt)
            if brain_response and brain_response != "Brain unavailable":
                summary = f"{summary}\n\nAnalysis:\n{brain_response}"

        elapsed = round(time.monotonic() - start_time, 6)
        result = {
            "success": True,
            "summary": summary,
            "stats": stats,
            "columns": columns,
            "row_count": row_count,
        }
        self._log_execution("analyze_csv", f"{path} | {query}".strip(" |"), True, result, elapsed)
        return result

    def math_eval(self, expression: str) -> dict:
        """Safely evaluate a mathematical expression using AST validation and restricted globals."""
        import ast
        import math
        import time

        start_time = time.monotonic()
        expr_text = expression if isinstance(expression, str) else str(expression)

        if not isinstance(expression, str) or not expression.strip():
            result = {"result": "Error: Empty expression", "expression": expr_text}
            self._log_execution("math_eval", expr_text, False, result, 0.0)
            return result

        try:
            literal_val = ast.literal_eval(expression.strip())
            if isinstance(literal_val, (int, float, complex)) and not isinstance(literal_val, bool):
                elapsed = round(time.monotonic() - start_time, 6)
                result = {"result": str(literal_val), "expression": expression}
                self._log_execution("math_eval", expression, True, result, elapsed)
                return result
        except Exception:
            pass

        def _safe_pow(base, exp):
            if isinstance(exp, (int, float)) and abs(exp) > 10000:
                raise ValueError("Exponent too large")
            if isinstance(base, (int, float)) and isinstance(exp, (int, float)):
                if abs(base) > 10000 and abs(exp) > 100:
                    raise ValueError("Power operands too large")
            return base ** exp

        safe_env = {
            "pi": math.pi,
            "e": math.e,
            "tau": math.tau,
            "inf": math.inf,
            "nan": math.nan,
            "abs": abs,
            "round": round,
            "min": min,
            "max": max,
            "sum": sum,
            "pow": _safe_pow,
            "sqrt": math.sqrt,
            "sin": math.sin,
            "cos": math.cos,
            "tan": math.tan,
            "asin": math.asin,
            "acos": math.acos,
            "atan": math.atan,
            "atan2": math.atan2,
            "sinh": math.sinh,
            "cosh": math.cosh,
            "tanh": math.tanh,
            "log": math.log,
            "log10": math.log10,
            "log2": math.log2,
            "exp": math.exp,
            "ceil": math.ceil,
            "floor": math.floor,
            "factorial": math.factorial,
            "gcd": math.gcd,
            "lcm": math.lcm,
            "degrees": math.degrees,
            "radians": math.radians,
            "hypot": math.hypot,
            "fabs": math.fabs,
            "fmod": math.fmod,
            "isfinite": math.isfinite,
            "isinf": math.isinf,
            "isnan": math.isnan,
        }

        allowed_binops = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)
        allowed_unaryops = (ast.UAdd, ast.USub)

        try:
            tree = ast.parse(expression.strip(), mode="eval")

            for node in ast.walk(tree):
                if isinstance(node, ast.Expression):
                    continue
                elif isinstance(node, ast.Constant):
                    if not isinstance(node.value, (int, float, complex)) or isinstance(node.value, bool):
                        raise ValueError(f"Unsupported constant type: {type(node.value).__name__}")
                elif isinstance(node, ast.BinOp):
                    if not isinstance(node.op, allowed_binops):
                        raise ValueError(f"Unsupported operator: {type(node.op).__name__}")
                elif isinstance(node, ast.UnaryOp):
                    if not isinstance(node.op, allowed_unaryops):
                        raise ValueError(f"Unsupported unary operator: {type(node.op).__name__}")
                elif isinstance(node, ast.Name):
                    if node.id not in safe_env:
                        raise NameError(f"Name '{node.id}' is not allowed")
                elif isinstance(node, ast.Call):
                    if not isinstance(node.func, ast.Name) or node.func.id not in safe_env:
                        raise ValueError("Only direct calls to safe math functions are allowed")
                    if node.keywords:
                        raise ValueError("Keyword arguments are not allowed")
                elif isinstance(node, (ast.Tuple, ast.List)):
                    continue
                elif isinstance(node, ast.Load):
                    continue
                elif isinstance(node, allowed_binops + allowed_unaryops):
                    continue
                else:
                    raise ValueError(f"Disallowed expression node: {type(node).__name__}")

            class _SafePowRewriter(ast.NodeTransformer):
                def visit_BinOp(self, node):
                    self.generic_visit(node)
                    if isinstance(node.op, ast.Pow):
                        return ast.Call(
                            func=ast.Name(id="pow", ctx=ast.Load()),
                            args=[node.left, node.right],
                            keywords=[],
                        )
                    return node

            safe_tree = _SafePowRewriter().visit(tree)
            ast.fix_missing_locations(safe_tree)
            compiled = compile(safe_tree, "<math_eval>", "eval")
            value = eval(compiled, {"__builtins__": {}}, safe_env)

            elapsed = round(time.monotonic() - start_time, 6)
            result = {"result": str(value), "expression": expression}
            self._log_execution("math_eval", expression, True, result, elapsed)
            return result
        except Exception as exc:
            elapsed = round(time.monotonic() - start_time, 6)
            result = {"result": f"Error: {exc}", "expression": expression}
            self._log_execution("math_eval", expression, False, result, elapsed)
            return result
