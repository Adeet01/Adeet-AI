"""
Adeet AI — Multi-Format Artifact & Document Manager
Supports real generation, validation, and desktop deployment of:
.xlsx, .docx, .pdf, .pptx, .csv, .txt, .md, .html, .css, .js, .py, .java, .cpp, .json, .svg, .zip, .png
Every generated artifact is strictly verified on disk (exists, size > 0, valid structure)
and registered for Download, native Save As, Open, and Share.
"""

import os
import re
import csv
import time
import json
import zipfile
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Dict, Any, List, Optional, Tuple

from core.paths import get_desktop_dir, get_user_data_dir


class ArtifactValidationError(Exception):
    pass


class ArtifactManager:
    def __init__(self):
        self._registry_file = os.path.join(get_user_data_dir(), "artifacts_index.json")

    def get_artifact_download_url(self, filename: str) -> str:
        safe_name = os.path.basename(filename or "artifact")
        return f"/api/artifacts/download/{urllib.parse.quote(safe_name)}"

    def get_downloads_fallback_dir(self) -> str:
        d = os.path.join(get_user_data_dir(), "artifacts")
        os.makedirs(d, exist_ok=True)
        return os.path.abspath(d)

    def get_desktop_directories(self) -> List[str]:
        """Returns active artifact destination directories cleanly (user Desktop + fallback)."""
        paths = []
        primary = get_desktop_dir()
        if primary and os.path.exists(primary):
            paths.append(os.path.abspath(primary))

        u_prof = os.environ.get("USERPROFILE", os.path.expanduser("~"))
        p1 = os.path.abspath(os.path.join(u_prof, "Desktop"))
        p2 = os.path.abspath(os.path.join(u_prof, "OneDrive", "Desktop"))
        for p in [p1, p2]:
            if os.path.exists(p) and p not in paths:
                paths.append(p)
        fallback = self.get_downloads_fallback_dir()
        if fallback not in paths:
            paths.append(fallback)
        return paths if paths else [fallback]

    def get_allowed_artifact_directories(self) -> List[str]:
        dirs = list(self.get_desktop_directories())
        u_prof = os.environ.get("USERPROFILE", os.path.expanduser("~"))
        for extra in [
            os.path.join(u_prof, "Downloads"),
            os.path.join(get_user_data_dir(), "workspace"),
            os.getcwd(),
        ]:
            ap = os.path.abspath(extra)
            if os.path.exists(ap) and ap not in dirs:
                dirs.append(ap)
        return dirs

    def sanitize_filename(self, filename: str, default_ext: str = "txt") -> str:
        raw = os.path.basename((filename or "").replace("\\", "/").strip())
        raw = re.sub(r"[^a-zA-Z0-9._\-]", "_", raw).strip("._")
        if not raw:
            raw = f"Adeet_Document_{int(time.time())}"
        ext = default_ext.lstrip(".").lower() if default_ext else "txt"
        if "." not in raw:
            raw = f"{raw}.{ext}"
        return raw

    def suggest_filename(self, prompt_text: str, ext: str, default_base: str = "Adeet_Document") -> str:
        clean_ext = ext.lstrip(".").lower()
        m_exact = re.search(rf"([a-zA-Z0-9_\-]{{2,48}}\.{re.escape(clean_ext)})\b", prompt_text or "", re.IGNORECASE)
        if m_exact:
            return self.sanitize_filename(m_exact.group(1), clean_ext)
        m_named = re.search(
            r"(?:named?|called|filename|titled?)\s+[\"']?([a-zA-Z0-9_\-\s]{2,40})[\"']?",
            prompt_text or "",
            re.IGNORECASE,
        )
        if m_named:
            stem = re.sub(r"[^a-zA-Z0-9]+", "_", m_named.group(1)).strip("_")
            if stem:
                return f"{stem[:42]}.{clean_ext}"
        topic = re.sub(
            r"\b(create|make|generate|write|export|save|download|build|prepare|give|me|a|an|the|this|as|into|for|about|on|of|with|my|report|document|file|sheet|spreadsheet|presentation|slides|deck|zip|archive|word|excel|powerpoint|pdf|docx|xlsx|pptx|csv|json|html|markdown|text|image|png)\b",
            " ",
            (prompt_text or "").lower(),
        )
        words = [w for w in re.findall(r"[a-z0-9]+", topic) if len(w) >= 2][:4]
        if words:
            stem = "_".join(w.capitalize() for w in words)
            return f"{stem}.{clean_ext}"
        return f"{default_base}.{clean_ext}"

    def resolve_conflict_path(self, directory: str, filename: str, avoid_overwrite: bool = False) -> str:
        os.makedirs(directory, exist_ok=True)
        cand = os.path.abspath(os.path.join(directory, filename))
        if not avoid_overwrite or not os.path.exists(cand):
            return cand
        stem, ext = os.path.splitext(filename)
        for idx in range(1, 100):
            nxt = os.path.abspath(os.path.join(directory, f"{stem}_{idx}{ext}"))
            if not os.path.exists(nxt):
                return nxt
        return os.path.abspath(os.path.join(directory, f"{stem}_{int(time.time())}{ext}"))

    def register_artifact(self, path: str, fmt: str = "", description: str = "") -> None:
        if not path or not os.path.isfile(path):
            return
        try:
            real_p = os.path.realpath(path)
            ext = (fmt or os.path.splitext(real_p)[1].lstrip(".") or "file").lower()
            entry = {
                "filename": os.path.basename(real_p),
                "path": real_p,
                "format": ext,
                "size": os.path.getsize(real_p),
                "description": description or f"{ext.upper()} artifact",
                "download_url": self.get_artifact_download_url(os.path.basename(real_p)),
                "created_at": time.time(),
            }
            items = self._load_registry()
            items = [it for it in items if os.path.realpath(it.get("path", "")) != real_p]
            items.insert(0, entry)
            items = items[:60]
            os.makedirs(os.path.dirname(self._registry_file), exist_ok=True)
            with open(self._registry_file, "w", encoding="utf-8") as f:
                json.dump(items, f, indent=2)
        except Exception:
            pass

    def _load_registry(self) -> List[Dict[str, Any]]:
        try:
            if os.path.exists(self._registry_file):
                with open(self._registry_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    return data
        except Exception:
            pass
        return []

    def list_recent_artifacts(self, limit: int = 30) -> List[Dict[str, Any]]:
        out = []
        for it in self._load_registry():
            p = it.get("path", "")
            if p and os.path.isfile(p) and os.path.getsize(p) > 0:
                it["size"] = os.path.getsize(p)
                out.append(it)
            if len(out) >= limit:
                break
        return out

    def resolve_artifact_path(self, filename_or_path: str) -> Optional[str]:
        raw = (filename_or_path or "").strip()
        if not raw:
            return None
        norm = os.path.realpath(raw)
        if os.path.isfile(norm) and os.path.getsize(norm) > 0:
            for base_dir in self.get_allowed_artifact_directories():
                base_real = os.path.realpath(base_dir)
                if norm == base_real or norm.startswith(base_real + os.sep):
                    return norm
            for it in self._load_registry():
                if os.path.realpath(it.get("path", "")) == norm:
                    return norm
        safe_name = os.path.basename(raw.replace("\\", "/"))
        if not safe_name or safe_name in (".", ".."):
            return None
        for it in self._load_registry():
            rp = os.path.realpath(it.get("path", ""))
            if it.get("filename") == safe_name and os.path.isfile(rp) and os.path.getsize(rp) > 0:
                return rp
        for base_dir in self.get_allowed_artifact_directories():
            base_real = os.path.realpath(base_dir)
            cand_real = os.path.realpath(os.path.join(base_real, safe_name))
            if (cand_real == base_real or cand_real.startswith(base_real + os.sep)) and os.path.isfile(cand_real) and os.path.getsize(cand_real) > 0:
                return cand_real
        return None

    def validate_svg(self, content: str) -> Tuple[bool, str]:
        try:
            content_stripped = (content or "").strip()
            match = re.search(r"```(?:xml|svg)?\s*([\s\S]*?)\s*```", content_stripped, re.IGNORECASE)
            raw = match.group(1).strip() if match else content_stripped
            root = ET.fromstring(raw)
            tag = root.tag.lower()
            if tag == "svg" or tag.endswith("}svg"):
                return True, raw
            return False, f"Root XML element is <{root.tag}> instead of <svg>"
        except Exception as e:
            return False, f"Malformed SVG XML: {str(e)}"

    def validate_json(self, content: str) -> Tuple[bool, str]:
        try:
            match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", (content or "").strip(), re.IGNORECASE)
            raw = match.group(1).strip() if match else (content or "").strip()
            json.loads(raw)
            return True, raw
        except Exception as e:
            return False, f"Invalid JSON syntax: {str(e)}"

    @staticmethod
    def _strip_md_inline(s: str) -> str:
        s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s or "")
        s = re.sub(r"`([^`]+)`", r"\1", s)
        s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
        return s.strip()

    @staticmethod
    def _parse_rows_from_any(data: Any) -> List[List[Any]]:
        if isinstance(data, list) and data:
            return [r if isinstance(r, (list, tuple)) else [r] for r in data]
        text = str(data or "").strip()
        rows: List[List[Any]] = []
        for ln in text.splitlines():
            tr = ln.strip()
            if not tr:
                continue
            if "|" in tr:
                if not tr.replace("|", "").replace("-", "").replace(":", "").strip():
                    continue
                rows.append([c.strip() for c in tr.strip("|").split("|")])
            elif "," in tr and len(tr.split(",")) >= 2:
                try:
                    rows.append(next(csv.reader([tr])))
                except Exception:
                    rows.append([c.strip() for c in tr.split(",")])
        if not rows:
            for ln in text.splitlines():
                t = ln.strip().lstrip("-*• ").strip()
                if not t:
                    continue
                if ":" in t and len(t.split(":", 1)[0]) <= 36:
                    k, v = t.split(":", 1)
                    rows.append([k.strip(), v.strip()])
                else:
                    rows.append([t])
        return rows or [["Item", "Details"], ["Adeet AI", "Generated Sheet"]]

    def create_excel(self, data: Any, filename: str, destination_dir: Optional[str] = None, avoid_overwrite: bool = False) -> Dict[str, Any]:
        """Generates a styled, verified .xlsx workbook via openpyxl."""
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter

        filename = self.sanitize_filename(filename or "Spreadsheet.xlsx", "xlsx")
        rows = self._parse_rows_from_any(data)

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Data"

        for r_idx, row in enumerate(rows):
            converted = []
            for c in row:
                if r_idx > 0 and isinstance(c, str):
                    s = c.strip().replace(",", "")
                    if re.fullmatch(r"-?\d+(?:\.\d+)?", s):
                        try:
                            converted.append(float(s) if "." in s else int(s))
                            continue
                        except Exception:
                            pass
                converted.append(str(c) if c is not None else "")
            ws.append(converted)

        if rows:
            header_fill = PatternFill(start_color="E8833A", end_color="E8833A", fill_type="solid")
            header_font = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
            stripe_fill = PatternFill(start_color="F8F7F4", end_color="F8F7F4", fill_type="solid")
            thin_border = Border(
                left=Side(style="thin", color="E6E3DC"),
                right=Side(style="thin", color="E6E3DC"),
                top=Side(style="thin", color="E6E3DC"),
                bottom=Side(style="thin", color="E6E3DC"),
            )
            for cell in ws[1]:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            for r_num in range(2, ws.max_row + 1):
                for cell in ws[r_num]:
                    cell.font = Font(name="Segoe UI", size=10)
                    cell.border = thin_border
                    if r_num % 2 == 0:
                        cell.fill = stripe_fill
                    cell.alignment = Alignment(vertical="center")
            for col in ws.columns:
                max_len = max(len(str(cell.value or "")) for cell in col)
                col_letter = get_column_letter(col[0].column)
                ws.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 48)

        target_dirs = [destination_dir] if destination_dir else self.get_desktop_directories()
        saved_paths = []
        for idx, d in enumerate(target_dirs):
            if not d:
                continue
            t_path = self.resolve_conflict_path(d, filename, avoid_overwrite=(avoid_overwrite and idx == 0))
            try:
                wb.save(t_path)
                if os.path.exists(t_path) and os.path.getsize(t_path) > 0:
                    test_wb = openpyxl.load_workbook(t_path, read_only=True)
                    test_wb.close()
                    saved_paths.append(t_path)
            except Exception as e:
                print(f"[ArtifactManager] Excel save/verify error at {t_path}: {e}")

        if not saved_paths:
            return {"status": "error", "error": f"Failed to verify created Excel file {filename} on disk."}

        primary = saved_paths[0]
        final_name = os.path.basename(primary)
        self.register_artifact(primary, "xlsx", f"Excel workbook ({len(rows)} rows)")
        return {
            "status": "success",
            "filename": final_name,
            "path": primary,
            "all_paths": saved_paths,
            "size": os.path.getsize(primary),
            "rows": len(rows),
            "columns": len(rows[0]) if rows else 0,
            "format": "xlsx",
            "download_url": self.get_artifact_download_url(final_name),
            "cmd_open": f'start "" "{primary}"',
            "cmd_reveal": f'explorer.exe /select,"{primary}"',
        }

    def create_docx(self, text_or_sections: Any, filename: str, destination_dir: Optional[str] = None, avoid_overwrite: bool = False) -> Dict[str, Any]:
        """Creates and verifies a styled .docx Word document with headings, lists, and tables."""
        try:
            import docx
        except ImportError:
            return {"status": "error", "error": "python-docx library is not available."}

        filename = self.sanitize_filename(filename or "Document.docx", "docx")
        doc = docx.Document()
        title = os.path.splitext(filename)[0].replace("_", " ").title()
        doc.add_heading(title, level=0)

        if isinstance(text_or_sections, str):
            lines = text_or_sections.splitlines()
            i = 0
            while i < len(lines):
                line = lines[i].rstrip()
                stripped = line.strip()
                if not stripped:
                    i += 1
                    continue
                if "|" in stripped and i + 1 < len(lines) and re.match(r"^\s*\|?(?:\s*:?-+:?\s*\|)+\s*$", lines[i + 1]):
                    tbl_lines = []
                    while i < len(lines) and "|" in lines[i]:
                        cur = lines[i].strip()
                        if cur.replace("|", "").replace("-", "").replace(":", "").strip():
                            tbl_lines.append([self._strip_md_inline(c) for c in cur.strip("|").split("|")])
                        i += 1
                    if tbl_lines:
                        cols = max(len(r) for r in tbl_lines)
                        table = doc.add_table(rows=len(tbl_lines), cols=cols)
                        table.style = "Table Grid"
                        for r_idx, row_vals in enumerate(tbl_lines):
                            for c_idx in range(cols):
                                table.cell(r_idx, c_idx).text = row_vals[c_idx] if c_idx < len(row_vals) else ""
                    continue
                if stripped.startswith("### "):
                    doc.add_heading(self._strip_md_inline(stripped[4:]), level=3)
                elif stripped.startswith("## "):
                    doc.add_heading(self._strip_md_inline(stripped[3:]), level=2)
                elif stripped.startswith("# "):
                    doc.add_heading(self._strip_md_inline(stripped[2:]), level=1)
                elif re.match(r"^[-*•]\s+", stripped):
                    doc.add_paragraph(self._strip_md_inline(re.sub(r"^[-*•]\s+", "", stripped)), style="List Bullet")
                elif re.match(r"^\d+\.\s+", stripped):
                    doc.add_paragraph(self._strip_md_inline(re.sub(r"^\d+\.\s+", "", stripped)), style="List Number")
                else:
                    doc.add_paragraph(self._strip_md_inline(stripped))
                i += 1
        elif isinstance(text_or_sections, list):
            for item in text_or_sections:
                doc.add_paragraph(str(item))

        target_dirs = [destination_dir] if destination_dir else self.get_desktop_directories()
        saved_paths = []
        for idx, d in enumerate(target_dirs):
            if not d:
                continue
            t_path = self.resolve_conflict_path(d, filename, avoid_overwrite=(avoid_overwrite and idx == 0))
            try:
                doc.save(t_path)
                if os.path.exists(t_path) and os.path.getsize(t_path) > 0:
                    _ = docx.Document(t_path)
                    saved_paths.append(t_path)
            except Exception as e:
                print(f"[ArtifactManager] Word doc save error: {e}")

        if not saved_paths:
            return {"status": "error", "error": f"Failed to write and verify Word document {filename}."}

        primary = saved_paths[0]
        final_name = os.path.basename(primary)
        self.register_artifact(primary, "docx", "Word document (.docx)")
        return {
            "status": "success",
            "filename": final_name,
            "path": primary,
            "all_paths": saved_paths,
            "size": os.path.getsize(primary),
            "format": "docx",
            "download_url": self.get_artifact_download_url(final_name),
            "cmd_open": f'start "" "{primary}"',
            "cmd_reveal": f'explorer.exe /select,"{primary}"',
        }

    def create_pdf(self, text: str, filename: str, destination_dir: Optional[str] = None, avoid_overwrite: bool = False) -> Dict[str, Any]:
        """Creates a word-wrapped, multi-page styled .pdf document using reportlab."""
        try:
            from reportlab.lib.pagesizes import letter
            from reportlab.pdfgen import canvas
            from reportlab.lib import colors
            from reportlab.lib.utils import simpleSplit
        except ImportError:
            return {"status": "error", "error": "reportlab library is not available."}

        filename = self.sanitize_filename(filename or "Document.pdf", "pdf")
        target_dirs = [destination_dir] if destination_dir else self.get_desktop_directories()
        saved_paths = []

        for idx, d in enumerate(target_dirs):
            if not d:
                continue
            t_path = self.resolve_conflict_path(d, filename, avoid_overwrite=(avoid_overwrite and idx == 0))
            try:
                c = canvas.Canvas(t_path, pagesize=letter)
                width, height = letter
                margin_x = 50
                max_w = width - (margin_x * 2)

                c.setFont("Helvetica-Bold", 18)
                c.setFillColor(colors.HexColor("#1C1B19"))
                title = os.path.splitext(filename)[0].replace("_", " ").title()
                c.drawString(margin_x, height - 52, title[:70])

                c.setFont("Helvetica", 9.5)
                c.setFillColor(colors.HexColor("#76736C"))
                c.drawString(margin_x, height - 70, "Generated by Adeet AI")
                c.setStrokeColor(colors.HexColor("#E8833A"))
                c.setLineWidth(1.5)
                c.line(margin_x, height - 78, width - margin_x, height - 78)

                y = height - 102
                page_num = 1

                def finish_footer():
                    c.setFont("Helvetica", 8.5)
                    c.setFillColor(colors.HexColor("#76736C"))
                    c.drawRightString(width - margin_x, 28, f"Page {page_num} · Adeet AI")

                for raw_line in (text or "").splitlines():
                    stripped = raw_line.strip()
                    if not stripped:
                        y -= 10
                        continue
                    is_h1 = stripped.startswith("# ")
                    is_h2 = stripped.startswith("## ") or stripped.startswith("### ")
                    is_bullet = bool(re.match(r"^[-*•]\s+", stripped))
                    clean = self._strip_md_inline(re.sub(r"^#{1,6}\s+|^[-*•]\s+", "", stripped))
                    if is_bullet:
                        clean = "• " + clean

                    font_name = "Helvetica-Bold" if (is_h1 or is_h2) else "Helvetica"
                    font_size = 13 if is_h1 else (11.5 if is_h2 else 10.5)
                    leading = 17 if (is_h1 or is_h2) else 14.5
                    indent = margin_x + (12 if is_bullet else 0)
                    avail_w = max_w - (12 if is_bullet else 0)
                    if is_h1 or is_h2:
                        y -= 4

                    wrapped = simpleSplit(clean, font_name, font_size, avail_w) or [""]
                    for wline in wrapped:
                        if y < 52:
                            finish_footer()
                            c.showPage()
                            page_num += 1
                            y = height - 52
                        c.setFont(font_name, font_size)
                        c.setFillColor(colors.HexColor("#1C1B19"))
                        c.drawString(indent, y, wline)
                        y -= leading

                finish_footer()
                c.save()

                if os.path.exists(t_path) and os.path.getsize(t_path) > 0:
                    with open(t_path, "rb") as pf:
                        if pf.read(5).startswith(b"%PDF"):
                            saved_paths.append(t_path)
            except Exception as e:
                print(f"[ArtifactManager] PDF creation error: {e}")

        if not saved_paths:
            return {"status": "error", "error": f"Failed to generate valid PDF at {filename}."}

        primary = saved_paths[0]
        final_name = os.path.basename(primary)
        self.register_artifact(primary, "pdf", "PDF document (.pdf)")
        return {
            "status": "success",
            "filename": final_name,
            "path": primary,
            "all_paths": saved_paths,
            "size": os.path.getsize(primary),
            "format": "pdf",
            "download_url": self.get_artifact_download_url(final_name),
            "cmd_open": f'start "" "{primary}"',
            "cmd_reveal": f'explorer.exe /select,"{primary}"',
        }

    def _split_text_into_slides(self, raw_text: str) -> List[Dict[str, str]]:
        sections: List[Dict[str, str]] = []
        cur_title = ""
        cur_lines: List[str] = []
        for ln in (raw_text or "").splitlines():
            st = ln.strip()
            if st == "---" and cur_lines:
                sections.append({"title": cur_title or f"Slide {len(sections) + 1}", "content": "\n".join(cur_lines)})
                cur_title, cur_lines = "", []
                continue
            m_hdr = re.match(r"^#{1,3}\s+(.*)$", st)
            if m_hdr:
                if cur_lines or cur_title:
                    sections.append({"title": cur_title or "Overview", "content": "\n".join(cur_lines)})
                cur_title = self._strip_md_inline(m_hdr.group(1))
                cur_lines = []
            elif st:
                cur_lines.append(self._strip_md_inline(re.sub(r"^[-*•]\s+", "• ", st)))
        if cur_lines or cur_title:
            sections.append({"title": cur_title or "Key Points", "content": "\n".join(cur_lines)})
        if not sections:
            sections = [{"title": "Overview", "content": self._strip_md_inline(raw_text or "Generated by Adeet AI")}]
        return sections[:16]

    def create_pptx(self, slides_or_text: Any, filename: str, destination_dir: Optional[str] = None, avoid_overwrite: bool = False) -> Dict[str, Any]:
        """Creates a verified multi-slide .pptx presentation using python-pptx."""
        try:
            import pptx
        except ImportError:
            return {"status": "error", "error": "python-pptx library is not available."}

        filename = self.sanitize_filename(filename or "Presentation.pptx", "pptx")
        slides_data = self._split_text_into_slides(slides_or_text) if isinstance(slides_or_text, str) else list(slides_or_text or [])

        prs = pptx.Presentation()
        title_slide_layout = prs.slide_layouts[0]
        bullet_slide_layout = prs.slide_layouts[1]

        title_text = os.path.splitext(filename)[0].replace("_", " ").title()
        slide = prs.slides.add_slide(title_slide_layout)
        slide.shapes.title.text = title_text
        if len(slide.placeholders) > 1:
            slide.placeholders[1].text = "Generated by Adeet AI"

        for s_info in slides_data:
            s = prs.slides.add_slide(bullet_slide_layout)
            s.shapes.title.text = s_info.get("title", "Slide")
            body_shape = s.shapes.placeholders[1]
            tf = body_shape.text_frame
            content = s_info.get("content", "")
            lines = [ln for ln in (content.splitlines() if isinstance(content, str) else content) if str(ln).strip()][:10]
            if lines:
                tf.text = str(lines[0])
                for extra in lines[1:]:
                    p = tf.add_paragraph()
                    p.text = str(extra)

        target_dirs = [destination_dir] if destination_dir else self.get_desktop_directories()
        saved_paths = []
        for idx, d in enumerate(target_dirs):
            if not d:
                continue
            t_path = self.resolve_conflict_path(d, filename, avoid_overwrite=(avoid_overwrite and idx == 0))
            try:
                prs.save(t_path)
                if os.path.exists(t_path) and os.path.getsize(t_path) > 0:
                    _ = pptx.Presentation(t_path)
                    saved_paths.append(t_path)
            except Exception as e:
                print(f"[ArtifactManager] PPTX save error: {e}")

        if not saved_paths:
            return {"status": "error", "error": f"Failed to save and verify PPTX presentation {filename}."}

        primary = saved_paths[0]
        final_name = os.path.basename(primary)
        self.register_artifact(primary, "pptx", f"PowerPoint deck ({len(slides_data) + 1} slides)")
        return {
            "status": "success",
            "filename": final_name,
            "path": primary,
            "all_paths": saved_paths,
            "size": os.path.getsize(primary),
            "slides": len(slides_data) + 1,
            "format": "pptx",
            "download_url": self.get_artifact_download_url(final_name),
            "cmd_open": f'start "" "{primary}"',
            "cmd_reveal": f'explorer.exe /select,"{primary}"',
        }

    def create_image(self, title_or_prompt: str, body_text: str, filename: str, destination_dir: Optional[str] = None, avoid_overwrite: bool = False) -> Dict[str, Any]:
        """Generates a crisp high-DPI visual PNG card/diagram via Pillow and verifies PNG integrity."""
        try:
            from PIL import Image, ImageDraw, ImageFont
        except ImportError:
            return {"status": "error", "error": "Pillow image generator is unavailable."}

        filename = self.sanitize_filename(filename or "Adeet_Visual.png", "png")
        w, h = 1200, 760
        img = Image.new("RGBA", (w, h), (0x1D, 0x1C, 0x1A, 255))
        draw = ImageDraw.Draw(img)

        # Warm card frame
        draw.rounded_rectangle([36, 36, w - 36, h - 36], radius=28, fill=(0x2B, 0x2A, 0x27, 255), outline=(0x3A, 0x38, 0x34, 255), width=2)
        draw.rounded_rectangle([64, 68, 128, 76], radius=4, fill=(0xE8, 0x83, 0x3A, 255))

        try:
            f_title = ImageFont.truetype("arialbd.ttf", 34)
            f_sub = ImageFont.truetype("arial.ttf", 19)
            f_body = ImageFont.truetype("arial.ttf", 22)
        except Exception:
            f_title = ImageFont.load_default()
            f_sub = f_title
            f_body = f_title

        title = self._strip_md_inline(title_or_prompt or "Adeet AI Visual")[:62]
        draw.text((64, 96), title, fill=(0xF0, 0xEE, 0xE8, 255), font=f_title)
        draw.text((64, 146), "Generated locally by Adeet AI", fill=(0xE8, 0x83, 0x3A, 255), font=f_sub)
        draw.line([(64, 184), (w - 64, 184)], fill=(0x3A, 0x38, 0x34, 255), width=2)

        y = 212
        lines_rendered = 0
        for raw_ln in (body_text or title).splitlines():
            clean = self._strip_md_inline(re.sub(r"^#{1,6}\s+", "", raw_ln.strip()))
            if not clean:
                y += 12
                continue
            while clean and y < h - 84:
                chunk = clean[:78]
                draw.text((64, y), chunk, fill=(0xE6, 0xE3, 0xDC, 255), font=f_body)
                clean = clean[78:].lstrip()
                y += 32
                lines_rendered += 1
            if y >= h - 84:
                break

        target_dirs = [destination_dir] if destination_dir else self.get_desktop_directories()
        saved_paths = []
        for idx, d in enumerate(target_dirs):
            if not d:
                continue
            t_path = self.resolve_conflict_path(d, filename, avoid_overwrite=(avoid_overwrite and idx == 0))
            try:
                img.save(t_path, "PNG")
                with Image.open(t_path) as check_im:
                    check_im.verify()
                if os.path.getsize(t_path) > 0:
                    saved_paths.append(t_path)
            except Exception as e:
                print(f"[ArtifactManager] PNG save error at {t_path}: {e}")

        if not saved_paths:
            return {"status": "error", "error": f"Failed to verify generated image {filename}."}

        primary = saved_paths[0]
        final_name = os.path.basename(primary)
        self.register_artifact(primary, "png", "PNG graphic (1200x760)")
        return {
            "status": "success",
            "filename": final_name,
            "path": primary,
            "all_paths": saved_paths,
            "size": os.path.getsize(primary),
            "format": "png",
            "download_url": self.get_artifact_download_url(final_name),
            "cmd_open": f'start "" "{primary}"',
            "cmd_reveal": f'explorer.exe /select,"{primary}"',
        }

    def create_text_file(self, content: str, filename: str, destination_dir: Optional[str] = None, overwrite: bool = True) -> Dict[str, Any]:
        """Creates and verifies UTF-8 text, Markdown, HTML, CSS, JS, Python, JSON, or SVG files."""
        filename = self.sanitize_filename(filename or "Note.txt", "txt")
        ext = os.path.splitext(filename)[1].lower()

        if ext == ".svg":
            valid, res = self.validate_svg(content)
            if not valid:
                return {"status": "error", "error": f"SVG validation failed: {res}"}
            content = res
        elif ext == ".json":
            valid, res = self.validate_json(content)
            if not valid:
                return {"status": "error", "error": f"JSON validation failed: {res}"}
            content = res

        target_dirs = [destination_dir] if destination_dir else self.get_desktop_directories()
        saved_paths = []
        for idx, d in enumerate(target_dirs):
            if not d:
                continue
            t_path = self.resolve_conflict_path(d, filename, avoid_overwrite=(not overwrite and idx == 0))
            try:
                with open(t_path, "w", encoding="utf-8") as f:
                    f.write(content)
                if os.path.exists(t_path) and os.path.getsize(t_path) > 0:
                    saved_paths.append(t_path)
            except Exception as e:
                print(f"[ArtifactManager] Text write error at {t_path}: {e}")

        if not saved_paths:
            return {"status": "error", "error": f"Failed to write and verify file '{filename}' on disk."}

        primary = saved_paths[0]
        final_name = os.path.basename(primary)
        fmt = ext.lstrip(".") or "txt"
        self.register_artifact(primary, fmt, f"{fmt.upper()} document")
        return {
            "status": "success",
            "filename": final_name,
            "path": primary,
            "all_paths": saved_paths,
            "size": os.path.getsize(primary),
            "format": fmt,
            "download_url": self.get_artifact_download_url(final_name),
            "cmd_open": f'start "" "{primary}"',
            "cmd_reveal": f'explorer.exe /select,"{primary}"',
        }

    def create_csv(self, rows_or_text: Any, filename: str, destination_dir: Optional[str] = None, avoid_overwrite: bool = False) -> Dict[str, Any]:
        """Creates and verifies a UTF-8 CSV file on disk."""
        filename = self.sanitize_filename(filename or "Data.csv", "csv")
        rows: List[List[str]] = []
        if isinstance(rows_or_text, list):
            for r in rows_or_text:
                rows.append([str(c) if c is not None else "" for c in (r if isinstance(r, (list, tuple)) else [r])])
        elif isinstance(rows_or_text, str):
            for line in rows_or_text.strip().splitlines():
                if "|" in line and not set(line.replace("|", "").replace("-", "").replace(":", "").strip()):
                    continue
                if "|" in line:
                    rows.append([c.strip() for c in line.strip("|").split("|")])
                elif "," in line:
                    rows.append(next(csv.reader([line])))
                elif line.strip():
                    rows.append([line.strip()])
        if not rows:
            rows = [["Title", "Details"], ["Adeet AI CSV", "Generated successfully"]]

        target_dirs = [destination_dir] if destination_dir else self.get_desktop_directories()
        saved_paths = []
        for idx, d in enumerate(target_dirs):
            if not d:
                continue
            t_path = self.resolve_conflict_path(d, filename, avoid_overwrite=(avoid_overwrite and idx == 0))
            try:
                with open(t_path, "w", encoding="utf-8", newline="") as f:
                    csv.writer(f).writerows(rows)
                if os.path.exists(t_path) and os.path.getsize(t_path) > 0:
                    saved_paths.append(t_path)
            except Exception as e:
                print(f"[ArtifactManager] CSV error at {t_path}: {e}")

        if not saved_paths:
            return {"status": "error", "error": f"Failed to verify CSV '{filename}' on disk."}

        primary = saved_paths[0]
        final_name = os.path.basename(primary)
        self.register_artifact(primary, "csv", f"CSV dataset ({len(rows)} rows)")
        return {
            "status": "success",
            "filename": final_name,
            "path": primary,
            "all_paths": saved_paths,
            "size": os.path.getsize(primary),
            "rows": len(rows),
            "format": "csv",
            "download_url": self.get_artifact_download_url(final_name),
            "cmd_open": f'start "" "{primary}"',
            "cmd_reveal": f'explorer.exe /select,"{primary}"',
        }

    def create_zip(self, files_map: Dict[str, str], filename: str, destination_dir: Optional[str] = None, avoid_overwrite: bool = False) -> Dict[str, Any]:
        """Creates and verifies a genuine .zip archive on disk."""
        filename = self.sanitize_filename(filename or "Archive.zip", "zip")
        if not files_map or not isinstance(files_map, dict):
            files_map = {"README.md": "# Adeet AI Archive\nGenerated cleanly on request.\n"}

        target_dirs = [destination_dir] if destination_dir else self.get_desktop_directories()
        saved_paths = []
        for idx, d in enumerate(target_dirs):
            if not d:
                continue
            t_path = self.resolve_conflict_path(d, filename, avoid_overwrite=(avoid_overwrite and idx == 0))
            try:
                with zipfile.ZipFile(t_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    for inner_name, content in files_map.items():
                        clean_inner = os.path.basename(str(inner_name or "file.txt"))
                        data = content if isinstance(content, (bytes, bytearray)) else str(content).encode("utf-8")
                        zf.writestr(clean_inner, data)
                with zipfile.ZipFile(t_path, "r") as zf_check:
                    if zf_check.testzip() is None and os.path.getsize(t_path) > 0:
                        saved_paths.append(t_path)
            except Exception as e:
                print(f"[ArtifactManager] ZIP error at {t_path}: {e}")

        if not saved_paths:
            return {"status": "error", "error": f"Failed to verify ZIP archive '{filename}' on disk."}

        primary = saved_paths[0]
        final_name = os.path.basename(primary)
        self.register_artifact(primary, "zip", f"ZIP archive ({len(files_map)} files)")
        return {
            "status": "success",
            "filename": final_name,
            "path": primary,
            "all_paths": saved_paths,
            "size": os.path.getsize(primary),
            "format": "zip",
            "download_url": self.get_artifact_download_url(final_name),
            "cmd_open": f'start "" "{primary}"',
            "cmd_reveal": f'explorer.exe /select,"{primary}"',
        }


artifact_manager = ArtifactManager()
