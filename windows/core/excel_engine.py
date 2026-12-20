"""
Adeet AI — Autonomous Excel Engine (.xlsx)
Generates styled, professional Microsoft Excel spreadsheets from raw markdown tables,
CSV text, JSON data, or user queries, saving them directly to the user's Desktop.
"""

import os
import re
import csv
import io
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

class ExcelEngine:
    def __init__(self):
        pass

    def get_desktop_directories(self):
        """Returns all valid desktop directories (standard + OneDrive if configured)."""
        desktops = []
        # Standard Desktop
        p1 = os.path.join(os.path.expanduser("~"), "Desktop")
        if os.path.exists(p1):
            desktops.append(p1)
        # OneDrive Desktop
        p2 = os.path.join(os.path.expanduser("~"), "OneDrive", "Desktop")
        if os.path.exists(p2) and p2 not in desktops:
            desktops.append(p2)
        return desktops if desktops else [os.path.expanduser("~")]

    def parse_table_from_text(self, text):
        """Extracts tabular data from markdown pipes, CSV blocks, or TSV."""
        # 1. Try Markdown Table (| col1 | col2 |)
        lines = [l.strip() for l in text.strip().splitlines() if l.strip()]
        md_table = []
        for line in lines:
            if line.startswith("|") and line.endswith("|"):
                parts = [c.strip() for c in line.strip("|").split("|")]
                # Skip divider rows (e.g. |---|---|)
                if all(re.match(r'^:?-+:?$', p) for p in parts):
                    continue
                md_table.append(parts)

        if len(md_table) >= 2:
            return md_table

        # 2. Try CSV code block
        csv_match = re.search(r'```(?:csv)?\n([\s\S]*?)```', text, re.IGNORECASE)
        if csv_match:
            csv_text = csv_match.group(1).strip()
            reader = csv.reader(io.StringIO(csv_text))
            rows = [r for r in reader if r]
            if len(rows) >= 2:
                return rows

        return None

    def create_excel(self, data, filename="Adeet_Report.xlsx", sheet_name="Data"):
        """
        Takes a 2D list of data, formats it cleanly into an .xlsx workbook,
        and saves it to the user's Desktop directories.
        """
        if not filename.endswith(".xlsx"):
            filename += ".xlsx"

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = sheet_name[:30]

        # Populate rows
        for row in data:
            ws.append([str(c) if c is not None else "" for c in row])

        if len(data) > 0:
            # Header styling
            header_fill = PatternFill(start_color="5B5BD6", end_color="5B5BD6", fill_type="solid")
            header_font = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
            thin_border = Border(
                left=Side(style='thin', color='E4E4E9'),
                right=Side(style='thin', color='E4E4E9'),
                top=Side(style='thin', color='E4E4E9'),
                bottom=Side(style='thin', color='E4E4E9')
            )

            for cell in ws[1]:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

            # Data rows styling
            for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=ws.max_column):
                for cell in row:
                    cell.font = Font(name="Segoe UI", size=10)
                    cell.border = thin_border
                    cell.alignment = Alignment(vertical="center")

            # Auto-fit column widths
            for col in ws.columns:
                max_len = max(len(str(cell.value or '')) for cell in col)
                col_letter = get_column_letter(col[0].column)
                ws.column_dimensions[col_letter].width = max(max_len + 5, 12)

        # Save to desktop directories
        saved_paths = []
        for d in self.get_desktop_directories():
            target_path = os.path.join(d, filename)
            try:
                wb.save(target_path)
                saved_paths.append(target_path)
            except Exception as e:
                print(f"[ExcelEngine] Error saving to {target_path}: {e}")

        primary_path = saved_paths[0] if saved_paths else None
        return {
            "status": "success" if primary_path else "error",
            "primary_path": primary_path,
            "all_paths": saved_paths,
            "rows_count": len(data),
            "cols_count": len(data[0]) if data else 0,
            "filename": filename
        }

excel_engine = ExcelEngine()
