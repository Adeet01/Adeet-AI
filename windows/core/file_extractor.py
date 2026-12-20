import base64
import hashlib
import io
import os
import re
import zlib
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_MAX_ATTACHMENT_MB = 10
MIN_ATTACHMENT_MB = 1
MAX_ATTACHMENT_MB_CAP = 100
CHUNK_SIZE = 64 * 1024
MAX_UI_PREVIEW_CHARS = 18000
MAX_PROMPT_TEXT_CHARS = 28000

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".ico"}
DOCX_EXTS = {".docx"}
PPTX_EXTS = {".pptx"}
XLSX_EXTS = {".xlsx", ".xlsm"}
PDF_EXTS = {".pdf"}
EXECUTABLE_OR_ARCHIVE_EXTS = {
    ".exe", ".dll", ".sys", ".msi", ".com", ".scr",
    ".zip", ".7z", ".rar", ".tar", ".gz", ".bin", ".iso",
}
TEXT_CODE_EXTS = {
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".log", ".json", ".jsonl",
    ".yaml", ".yml", ".xml", ".toml", ".ini", ".cfg", ".conf", ".env",
    ".py", ".pyw", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
    ".html", ".htm", ".css", ".scss", ".sql", ".lua", ".luau",
    ".c", ".h", ".cpp", ".hpp", ".cc", ".cs", ".java", ".go", ".rs",
    ".rb", ".php", ".swift", ".kt", ".sh", ".bash", ".zsh", ".bat", ".cmd", ".ps1",
}


def clamp_max_attachment_mb(value: Any) -> int:
    try:
        parsed = int(float(value))
    except (TypeError, ValueError):
        return DEFAULT_MAX_ATTACHMENT_MB
    return max(MIN_ATTACHMENT_MB, min(MAX_ATTACHMENT_MB_CAP, parsed))


def get_max_attachment_mb(ai_engine: Any = None) -> int:
    if ai_engine is not None and isinstance(getattr(ai_engine, "config", None), dict):
        return clamp_max_attachment_mb(ai_engine.config.get("max_attachment_mb", DEFAULT_MAX_ATTACHMENT_MB))
    return DEFAULT_MAX_ATTACHMENT_MB


def _human_size(num_bytes: int) -> str:
    size = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0 or unit == "GB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{num_bytes} B"


def _read_stream_bounded(stream: Any, max_bytes: int) -> Tuple[Optional[bytes], int, bool]:
    """Reads a stream in 64 KB chunks, aborting immediately if size exceeds max_bytes."""
    buf = io.BytesIO()
    total = 0
    try:
        while True:
            chunk = stream.read(CHUNK_SIZE)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                return None, total, True
            buf.write(chunk)
        return buf.getvalue(), total, False
    finally:
        buf.close()


def _decode_pdf_literal(raw_bytes: bytes) -> str:
    if raw_bytes.startswith(b"\xfe\xff"):
        try:
            return raw_bytes[2:].decode("utf-16-be", errors="ignore")
        except Exception:
            pass
    try:
        return raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return raw_bytes.decode("latin-1", errors="ignore")


def _unescape_pdf_string(segment: bytes) -> str:
    out = bytearray()
    i = 0
    n = len(segment)
    escapes = {
        ord("n"): 10,
        ord("r"): 13,
        ord("t"): 9,
        ord("b"): 8,
        ord("f"): 12,
        ord("("): 40,
        ord(")"): 41,
        ord("\\"): 92,
    }
    while i < n:
        ch = segment[i]
        if ch == 92 and i + 1 < n:  # backslash
            nxt = segment[i + 1]
            if nxt in escapes:
                out.append(escapes[nxt])
                i += 2
                continue
            if 48 <= nxt <= 55:  # octal \ddd
                oct_digits = bytes([nxt])
                j = i + 2
                while j < min(n, i + 4) and 48 <= segment[j] <= 55:
                    oct_digits += bytes([segment[j]])
                    j += 1
                out.append(int(oct_digits, 8) & 0xFF)
                i = j
                continue
            if nxt in (10, 13):
                i += 2
                if nxt == 13 and i < n and segment[i] == 10:
                    i += 1
                continue
        out.append(ch)
        i += 1
    return _decode_pdf_literal(bytes(out))


def _extract_pdf_text_bytes(raw: bytes) -> Dict[str, Any]:
    page_count = len(re.findall(rb"/Type\s*/Page\b(?!s)", raw))
    encrypted = bool(re.search(rb"/Encrypt\b", raw))
    extracted_parts: List[str] = []
    char_budget = 0

    if not encrypted:
        # Collect uncompressed and FlateDecode stream blocks safely
        stream_blocks: List[bytes] = []
        for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
            blob = match.group(1)
            decompressed = None
            try:
                decompressed = zlib.decompress(blob)
            except Exception:
                try:
                    decompressed = zlib.decompress(blob.strip(b"\r\n"))
                except Exception:
                    decompressed = blob
            if decompressed:
                stream_blocks.append(decompressed)
            if len(stream_blocks) > 400:
                break

        # Scan text operators Tj / TJ
        literal_re = re.compile(rb"\((?:\\.|[^\\()])*\)")
        tj_block_re = re.compile(rb"(?:BT\b.*?ET\b)|(?:\((?:\\.|[^\\()])*\)\s*Tj)|(?:\[(.*?)\]\s*TJ)", re.DOTALL)
        for blk in stream_blocks:
            if b"Tj" not in blk and b"TJ" not in blk and b"BT" not in blk:
                continue
            for m in tj_block_re.finditer(blk):
                chunk_bytes = m.group(0)
                strings_in_chunk = [
                    _unescape_pdf_string(s.group(0)[1:-1])
                    for s in literal_re.finditer(chunk_bytes)
                ]
                joined = "".join(strings_in_chunk).strip()
                if joined and any(c.isalnum() for c in joined):
                    extracted_parts.append(joined)
                    char_budget += len(joined) + 1
                    if char_budget >= MAX_PROMPT_TEXT_CHARS:
                        break
            if char_budget >= MAX_PROMPT_TEXT_CHARS:
                break

    text = "\n".join(extracted_parts).strip()
    if encrypted and not text:
        note = "PDF is encrypted; text preview unavailable."
    elif not text:
        note = "PDF appears to be image/vector-based or compressed without extractable text streams."
    else:
        note = ""

    return {
        "text": text[:MAX_PROMPT_TEXT_CHARS],
        "truncated": char_budget >= MAX_PROMPT_TEXT_CHARS,
        "meta": {
            "pages": page_count or None,
            "encrypted": encrypted,
            "note": note,
        },
    }


def _extract_docx_bytes(raw: bytes) -> Dict[str, Any]:
    import docx  # python-docx

    doc = docx.Document(io.BytesIO(raw))
    lines: List[str] = []
    total_chars = 0
    for p in doc.paragraphs:
        txt = (p.text or "").strip()
        if txt:
            lines.append(txt)
            total_chars += len(txt) + 1
        if total_chars >= MAX_PROMPT_TEXT_CHARS:
            break
    if total_chars < MAX_PROMPT_TEXT_CHARS:
        for tbl in doc.tables:
            for row in tbl.rows:
                cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                line = " | ".join(cells).strip()
                if line:
                    lines.append(line)
                    total_chars += len(line) + 1
                if total_chars >= MAX_PROMPT_TEXT_CHARS:
                    break
            if total_chars >= MAX_PROMPT_TEXT_CHARS:
                break
    text = "\n".join(lines)
    return {
        "text": text[:MAX_PROMPT_TEXT_CHARS],
        "truncated": total_chars >= MAX_PROMPT_TEXT_CHARS,
        "meta": {
            "paragraphs": len(doc.paragraphs),
            "tables": len(doc.tables),
        },
    }


def _extract_xlsx_bytes(raw: bytes) -> Dict[str, Any]:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    lines: List[str] = []
    total_chars = 0
    sheet_names = list(wb.sheetnames)
    try:
        for sname in sheet_names[:10]:
            ws = wb[sname]
            lines.append(f"=== Sheet: {sname} ===")
            row_count = 0
            for row in ws.iter_rows(values_only=True):
                row_vals = ["" if v is None else str(v) for v in row[:20]]
                if any(row_vals):
                    line = " | ".join(row_vals)
                    lines.append(line)
                    total_chars += len(line) + 1
                row_count += 1
                if row_count >= 120 or total_chars >= MAX_PROMPT_TEXT_CHARS:
                    break
            if total_chars >= MAX_PROMPT_TEXT_CHARS:
                break
    finally:
        wb.close()

    text = "\n".join(lines)
    return {
        "text": text[:MAX_PROMPT_TEXT_CHARS],
        "truncated": total_chars >= MAX_PROMPT_TEXT_CHARS,
        "meta": {
            "sheets": sheet_names,
        },
    }


def _extract_pptx_bytes(raw: bytes) -> Dict[str, Any]:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(raw))
    slides_out: List[str] = []
    total_chars = 0
    for idx, slide in enumerate(prs.slides, start=1):
        texts: List[str] = []
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False) and shape.text_frame:
                for para in shape.text_frame.paragraphs:
                    t = (para.text or "").strip()
                    if t:
                        texts.append(t)
        if texts:
            block = f"--- Slide {idx} ---\n" + "\n".join(texts)
            slides_out.append(block)
            total_chars += len(block) + 1
            if total_chars >= MAX_PROMPT_TEXT_CHARS:
                break
    text = "\n\n".join(slides_out)
    return {
        "text": text[:MAX_PROMPT_TEXT_CHARS],
        "truncated": total_chars >= MAX_PROMPT_TEXT_CHARS,
        "meta": {"slides_total": len(prs.slides)},
    }


def _extract_image_bytes(raw: bytes, filename: str, mime_type: str) -> Dict[str, Any]:
    from PIL import Image

    with Image.open(io.BytesIO(raw)) as img:
        orig_w, orig_h = img.size
        fmt = (img.format or "PNG").upper()
        # Bound vision payload resolution to avoid memory spikes on 4K/8K screenshots
        work = img.copy()
        try:
            if max(orig_w, orig_h) > 1920:
                work.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
            out_buf = io.BytesIO()
            save_fmt = "JPEG" if fmt in ("JPEG", "JPG") else "PNG"
            if save_fmt == "JPEG" and work.mode not in ("RGB", "L"):
                work = work.convert("RGB")
            work.save(out_buf, format=save_fmt, quality=85 if save_fmt == "JPEG" else None)
            encoded = base64.b64encode(out_buf.getvalue()).decode("ascii")
            out_buf.close()
        finally:
            work.close()

    out_mime = f"image/{'jpeg' if save_fmt == 'JPEG' else 'png'}"
    return {
        "kind": "image",
        "text": "",
        "truncated": False,
        "image": {
            "data": encoded,
            "mime_type": out_mime,
            "name": filename,
        },
        "meta": {
            "width": orig_w,
            "height": orig_h,
            "format": fmt,
        },
    }


def extract_attachment_payload(
    stream: Any,
    filename: str,
    mime_type: str = "",
    max_mb: int = DEFAULT_MAX_ATTACHMENT_MB,
) -> Dict[str, Any]:
    """
    Safely inspects and extracts text/metadata from an uploaded file stream without
    executing uploaded scripts or binaries and enforcing a strict byte ceiling.
    """
    safe_name = os.path.basename((filename or "attachment").strip()) or "attachment"
    ext = os.path.splitext(safe_name)[1].lower()
    clamped_mb = clamp_max_attachment_mb(max_mb)
    max_bytes = clamped_mb * 1024 * 1024

    raw, size_bytes, too_large = _read_stream_bounded(stream, max_bytes)
    if too_large or raw is None:
        return {
            "status": "error",
            "too_large": True,
            "name": safe_name,
            "size": size_bytes,
            "size_label": _human_size(size_bytes),
            "max_mb": clamped_mb,
            "error": f"'{safe_name}' exceeds the {clamped_mb} MB attachment limit.",
        }

    base_info: Dict[str, Any] = {
        "status": "success",
        "name": safe_name,
        "ext": ext,
        "mime_type": mime_type or "application/octet-stream",
        "size": size_bytes,
        "size_label": _human_size(size_bytes),
        "truncated": False,
        "content": "",
        "preview_text": "",
        "image": None,
        "meta": {},
    }

    if ext in IMAGE_EXTS or (mime_type or "").startswith("image/"):
        try:
            img_info = _extract_image_bytes(raw, safe_name, mime_type)
            base_info.update(img_info)
            base_info["preview_text"] = (
                f"Image {img_info['meta'].get('format', '')} "
                f"({img_info['meta'].get('width')}x{img_info['meta'].get('height')})"
            )
            return base_info
        except Exception as exc:
            return {**base_info, "status": "error", "error": f"Unable to decode image: {exc}"}

    if ext in PDF_EXTS:
        try:
            pdf_info = _extract_pdf_text_bytes(raw)
            base_info["kind"] = "pdf"
            base_info["content"] = pdf_info["text"]
            base_info["preview_text"] = pdf_info["text"][:MAX_UI_PREVIEW_CHARS] or pdf_info["meta"].get("note", "")
            base_info["truncated"] = pdf_info["truncated"]
            base_info["meta"] = pdf_info["meta"]
            return base_info
        except Exception as exc:
            return {**base_info, "status": "error", "kind": "pdf", "error": f"Unable to inspect PDF: {exc}"}

    if ext in DOCX_EXTS:
        try:
            doc_info = _extract_docx_bytes(raw)
            base_info["kind"] = "document"
            base_info["content"] = doc_info["text"]
            base_info["preview_text"] = doc_info["text"][:MAX_UI_PREVIEW_CHARS]
            base_info["truncated"] = doc_info["truncated"]
            base_info["meta"] = doc_info["meta"]
            return base_info
        except Exception as exc:
            return {**base_info, "status": "error", "kind": "document", "error": f"Unable to parse DOCX: {exc}"}

    if ext in XLSX_EXTS:
        try:
            xls_info = _extract_xlsx_bytes(raw)
            base_info["kind"] = "spreadsheet"
            base_info["content"] = xls_info["text"]
            base_info["preview_text"] = xls_info["text"][:MAX_UI_PREVIEW_CHARS]
            base_info["truncated"] = xls_info["truncated"]
            base_info["meta"] = xls_info["meta"]
            return base_info
        except Exception as exc:
            return {**base_info, "status": "error", "kind": "spreadsheet", "error": f"Unable to parse XLSX: {exc}"}

    if ext in PPTX_EXTS:
        try:
            pptx_info = _extract_pptx_bytes(raw)
            base_info["kind"] = "presentation"
            base_info["content"] = pptx_info["text"]
            base_info["preview_text"] = pptx_info["text"][:MAX_UI_PREVIEW_CHARS]
            base_info["truncated"] = pptx_info["truncated"]
            base_info["meta"] = pptx_info["meta"]
            return base_info
        except Exception as exc:
            return {**base_info, "status": "error", "kind": "presentation", "error": f"Unable to parse PPTX: {exc}"}

    if ext in EXECUTABLE_OR_ARCHIVE_EXTS:
        digest = hashlib.sha256(raw).hexdigest()[:16]
        base_info["kind"] = "binary"
        base_info["meta"] = {"sha256_prefix": digest, "execution_blocked": True}
        base_info["preview_text"] = (
            f"Binary / archive file ({_human_size(size_bytes)}). "
            f"SHA-256 prefix: {digest}. Uploaded binaries are never executed automatically."
        )
        return base_info

    # Text / code / unknown sniff
    is_text = ext in TEXT_CODE_EXTS or (mime_type or "").startswith("text/")
    if not is_text:
        # Null-byte check in first 4 KB to avoid dumping raw binary noise
        sample = raw[:4096]
        is_text = b"\x00" not in sample

    if is_text:
        try:
            decoded = raw.decode("utf-8")
        except UnicodeDecodeError:
            decoded = raw.decode("latin-1", errors="replace")
        line_count = decoded.count("\n") + (1 if decoded else 0)
        truncated = len(decoded) > MAX_PROMPT_TEXT_CHARS
        base_info["kind"] = "code" if ext in {".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".json", ".lua", ".luau", ".c", ".cpp", ".cs", ".java", ".go", ".rs", ".sql", ".ps1", ".bat", ".sh"} else "text"
        base_info["content"] = decoded[:MAX_PROMPT_TEXT_CHARS]
        base_info["preview_text"] = decoded[:MAX_UI_PREVIEW_CHARS]
        base_info["truncated"] = truncated
        base_info["meta"] = {"lines": line_count}
        return base_info

    digest = hashlib.sha256(raw).hexdigest()[:16]
    base_info["kind"] = "binary"
    base_info["meta"] = {"sha256_prefix": digest, "execution_blocked": True}
    base_info["preview_text"] = f"Binary file ({_human_size(size_bytes)}). SHA-256 prefix: {digest}."
    return base_info
