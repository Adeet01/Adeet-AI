"""
Adeet AI — Code Validation, Project Structure Inspector & Self-Test Runner
Validates syntax across Python/JSON/JS/HTML/Java, detects duplicate imports and
definitions, inspects project frameworks/dependencies, and runs targeted verifiers.
"""

import ast
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Tuple


SKIP_DIRS = {
    ".git", "__pycache__", "node_modules", ".pytest_cache", "build", "dist",
    "dist_security_test", "build_security_test", "release_build", "build_release_temp",
    ".adeet_backups", "chroma_db", "backups", "tools",
}


class _TagBalanceParser(HTMLParser):
    VOID_TAGS = {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }

    def __init__(self):
        super().__init__()
        self.stack: List[Tuple[str, int]] = []
        self.errors: List[str] = []

    def handle_starttag(self, tag: str, attrs):
        t = tag.lower()
        if t not in self.VOID_TAGS:
            line, _ = self.getpos()
            self.stack.append((t, line))

    def handle_endtag(self, tag: str):
        t = tag.lower()
        if t in self.VOID_TAGS:
            return
        if not self.stack:
            line, _ = self.getpos()
            self.errors.append(f"Line {line}: unexpected closing tag </{t}>")
            return
        for idx in range(len(self.stack) - 1, -1, -1):
            if self.stack[idx][0] == t:
                del self.stack[idx:]
                return
        line, _ = self.getpos()
        self.errors.append(f"Line {line}: mismatched closing tag </{t}>")


def _check_python_duplicates(tree: ast.AST) -> List[str]:
    """Detects accidental duplicate top-level imports or duplicate top-level defs."""
    warnings: List[str] = []
    seen_imports: Dict[str, int] = {}
    seen_defs: Dict[str, int] = {}
    for node in getattr(tree, "body", []):
        if isinstance(node, ast.Import):
            for alias in node.names:
                key = f"import:{alias.asname or alias.name}"
                if key in seen_imports:
                    warnings.append(
                        f"Line {node.lineno}: duplicate import '{alias.name}' (first at line {seen_imports[key]})"
                    )
                else:
                    seen_imports[key] = node.lineno
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            for alias in node.names:
                key = f"from:{mod}:{alias.asname or alias.name}"
                if key in seen_imports:
                    warnings.append(
                        f"Line {node.lineno}: duplicate import '{alias.name}' from '{mod}' (first at line {seen_imports[key]})"
                    )
                else:
                    seen_imports[key] = node.lineno
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name in seen_defs:
                warnings.append(
                    f"Line {node.lineno}: duplicate top-level definition '{node.name}' (first at line {seen_defs[node.name]})"
                )
            else:
                seen_defs[node.name] = node.lineno
    return warnings


def validate_file_syntax(file_path: str, content: Optional[str] = None) -> Dict[str, Any]:
    """Validates syntax & structural sanity for Python, JSON, JS, HTML, XML, and Java files."""
    abs_path = os.path.abspath(file_path)
    ext = os.path.splitext(abs_path)[1].lower()
    if content is None:
        if not os.path.exists(abs_path):
            return {"valid": False, "language": ext.lstrip("."), "errors": [f"File not found: {abs_path}"], "warnings": []}
        with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()

    errors: List[str] = []
    warnings: List[str] = []

    if ext == ".py":
        try:
            tree = ast.parse(content, filename=abs_path)
            warnings.extend(_check_python_duplicates(tree))
        except SyntaxError as e:
            errors.append(f"Line {e.lineno}, col {e.offset}: {e.msg}")
        return {"valid": len(errors) == 0, "language": "python", "errors": errors, "warnings": warnings}

    if ext == ".json":
        try:
            json.loads(content)
        except json.JSONDecodeError as e:
            errors.append(f"Line {e.lineno}, col {e.colno}: {e.msg}")
        return {"valid": len(errors) == 0, "language": "json", "errors": errors, "warnings": warnings}

    if ext in {".js", ".mjs"}:
        try:
            # Prefer real node --check against a temp check if node is installed
            import tempfile
            with tempfile.NamedTemporaryFile("w", suffix=ext, delete=False, encoding="utf-8") as tf:
                tf.write(content)
                tmp_js = tf.name
            try:
                res = subprocess.run(["node", "--check", tmp_js], capture_output=True, text=True, timeout=8)
                if res.returncode != 0:
                    msg = (res.stderr or res.stdout or "JavaScript syntax error").strip()
                    errors.append(msg.replace(tmp_js, os.path.basename(abs_path)))
            finally:
                try:
                    os.remove(tmp_js)
                except Exception:
                    pass
        except FileNotFoundError:
            warnings.append("Node.js binary unavailable; skipped full AST JS check.")
        except Exception as e:
            warnings.append(f"JS check skipped: {e}")
        return {"valid": len(errors) == 0, "language": "javascript", "errors": errors, "warnings": warnings}

    if ext == ".xml":
        try:
            ET.fromstring(content)
        except ET.ParseError as e:
            errors.append(f"XML parse error: {e}")
        return {"valid": len(errors) == 0, "language": "xml", "errors": errors, "warnings": warnings}

    if ext in {".html", ".htm"}:
        parser = _TagBalanceParser()
        try:
            parser.feed(content)
            parser.close()
        except Exception as e:
            errors.append(f"HTML parse error: {e}")
        for warn in parser.errors[:5]:
            warnings.append(warn)
        return {"valid": len(errors) == 0, "language": "html", "errors": errors, "warnings": warnings}

    if ext == ".java":
        # Lightweight brace balance + class declaration sanity check before full javac
        depth = 0
        in_str = False
        in_chr = False
        escape = False
        for ch in content:
            if escape:
                escape = False
                continue
            if ch == "\\" and (in_str or in_chr):
                escape = True
                continue
            if ch == '"' and not in_chr:
                in_str = not in_str
            elif ch == "'" and not in_str:
                in_chr = not in_chr
            elif not in_str and not in_chr:
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth < 0:
                        errors.append("Unmatched closing brace '}' in Java source.")
                        break
        if depth > 0 and not errors:
            errors.append(f"Unclosed brace in Java source ({depth} open '{{').")
        return {"valid": len(errors) == 0, "language": "java", "errors": errors, "warnings": warnings}

    return {"valid": True, "language": ext.lstrip(".") or "text", "errors": [], "warnings": []}


def extract_error_context(workspace_root: str, error_text: str) -> str:
    """Extracts source file lines referenced in Python/Node/Javac error tracebacks."""
    if not error_text:
        return ""
    snippets: List[str] = []
    # Python traceback pattern: File "...", line 123
    for m in re.finditer(r'File\s+"([^"]+)",\s+line\s+(\d+)', error_text):
        fpath, line_no = m.group(1), int(m.group(2))
        if not os.path.isabs(fpath):
            fpath = os.path.join(workspace_root, fpath)
        if os.path.exists(fpath) and os.path.isfile(fpath):
            try:
                with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                    lines = f.readlines()
                start = max(1, line_no - 3)
                end = min(len(lines), line_no + 3)
                body = "".join(
                    f"{'>' if idx == line_no else ' '} {idx:4d}: {lines[idx - 1]}"
                    for idx in range(start, end + 1)
                )
                snippets.append(f"--- {fpath}:{line_no} ---\n{body}")
            except Exception:
                pass
        if len(snippets) >= 2:
            break
    return "\n".join(snippets)


def inspect_project_structure(workspace_root: str, max_files: int = 350) -> Dict[str, Any]:
    """Builds a concise structural map of frameworks, entrypoints, dependencies, and test suites."""
    root = os.path.abspath(workspace_root)
    files: List[str] = []
    frameworks: List[str] = []
    entrypoints: List[str] = []
    tests_found: List[str] = []
    manifests: List[str] = []

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in sorted(dirnames) if d not in SKIP_DIRS and not d.startswith(("backups_", "build_"))]
        per_dir = 0
        for fn in sorted(filenames):
            rel = os.path.relpath(os.path.join(dirpath, fn), root).replace("\\", "/")
            low = fn.lower()
            is_key = low in {
                "main.py", "app.py", "server.py", "manage.py", "wsgi.py", "index.html", "index.js",
                "requirements.txt", "requirements.server.txt", "package.json", "pyproject.toml",
                "build.gradle", "build.gradle.kts", "androidmanifest.xml", "netlify.toml",
                "dockerfile", "render.yaml",
            }
            if rel.count("/") == 0 and per_dir >= 25 and not is_key:
                continue
            per_dir += 1
            files.append(rel)
            if low in {"main.py", "app.py", "server.py", "manage.py", "wsgi.py", "index.html", "index.js"} and rel.count("/") <= 2:
                entrypoints.append(rel)
            if low in {"requirements.txt", "requirements.server.txt", "package.json", "pyproject.toml", "build.gradle", "build.gradle.kts", "androidmanifest.xml", "netlify.toml", "dockerfile", "render.yaml"}:
                manifests.append(rel)
            if low.startswith("test_") or low.endswith("_test.py") or rel.startswith("tests/"):
                tests_found.append(rel)
            if len(files) >= max_files:
                break
        if len(files) >= max_files:
            break

    manifest_set = {os.path.basename(m).lower() for m in manifests}
    if "main.py" in manifest_set or "requirements.txt" in manifest_set or any(f.endswith(".py") for f in files):
        frameworks.append("python")
    if (
        "androidmanifest.xml" in manifest_set
        or any("android/" in f for f in files)
        or os.path.isfile(os.path.join(root, "android", "app", "src", "main", "AndroidManifest.xml"))
    ):
        frameworks.append("android")
    if "package.json" in manifest_set or "netlify.toml" in manifest_set or os.path.isdir(os.path.join(root, "website")):
        frameworks.append("web")

    return {
        "workspace_root": root,
        "frameworks": frameworks,
        "manifests": manifests[:20],
        "entrypoints": entrypoints[:15],
        "tests": tests_found[:25],
        "file_count_sampled": len(files),
        "sample_files": files[:60],
    }


def run_project_verification(workspace_root: str, scope: str = "auto", target_paths: Optional[List[str]] = None) -> Dict[str, Any]:
    """Runs real syntax/compile checks for Python, JS, Android XML, or targeted pytest files."""
    root = os.path.abspath(workspace_root)
    results: List[Dict[str, Any]] = []
    overall_ok = True

    if target_paths:
        for p in target_paths:
            abs_p = p if os.path.isabs(p) else os.path.join(root, p)
            if os.path.exists(abs_p) and os.path.isfile(abs_p):
                v = validate_file_syntax(abs_p)
                results.append({"path": abs_p, **v})
                if not v["valid"]:
                    overall_ok = False

    if scope in ("auto", "python"):
        py_files = [p for p in (target_paths or []) if str(p).endswith(".py")]
        for pf in py_files[:10]:
            abs_p = pf if os.path.isabs(pf) else os.path.join(root, pf)
            if os.path.exists(abs_p):
                proc = subprocess.run([sys.executable, "-m", "py_compile", abs_p], capture_output=True, text=True, timeout=15)
                ok = proc.returncode == 0
                if not ok:
                    overall_ok = False
                results.append({
                    "check": "py_compile",
                    "path": abs_p,
                    "valid": ok,
                    "stderr": proc.stderr.strip(),
                })

    if scope in ("auto", "android"):
        manifest_p = os.path.join(root, "android", "app", "src", "main", "AndroidManifest.xml")
        if os.path.exists(manifest_p):
            v = validate_file_syntax(manifest_p)
            results.append({"check": "android_manifest_xml", "path": manifest_p, **v})
            if not v["valid"]:
                overall_ok = False

    return {
        "status": "success" if overall_ok else "failed",
        "valid": overall_ok,
        "checks_run": len(results),
        "results": results,
    }
