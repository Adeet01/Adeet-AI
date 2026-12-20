"""
Verification script for Adeet AI formatting, execution, and artifact management.
"""

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import openpyxl
from core.paths import get_desktop_dir
from core.artifact_manager import artifact_manager
from core.execution_service import execution_service

def test_all():
    print("--- 1. Testing ArtifactManager ---")
    # SVG validation
    valid_svg = '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"><circle cx="50" cy="50" r="40" stroke="green" stroke-width="4" fill="yellow" /></svg>'
    ok, res = artifact_manager.validate_svg(valid_svg)
    assert ok, f"SVG validation failed: {res}"
    print("SVG validation: PASS")

    # Word Doc creation
    doc_res = artifact_manager.create_docx("# Verification Title\nThis is a real document.", "Verification_Test.docx")
    assert doc_res["status"] == "success" and os.path.exists(doc_res["path"]), "Docx failed"
    print("DOCX creation & verification: PASS")

    # PDF creation
    pdf_res = artifact_manager.create_pdf("Verification Title\nSample verified PDF content.", "Verification_Test.pdf")
    assert pdf_res["status"] == "success" and os.path.exists(pdf_res["path"]), "PDF failed"
    print("PDF creation & verification: PASS")

    # PPTX creation
    pptx_res = artifact_manager.create_pptx([{"title": "Slide 1", "content": "Presentation bullet point"}], "Verification_Test.pptx")
    assert pptx_res["status"] == "success" and os.path.exists(pptx_res["path"]), "PPTX failed"
    print("PPTX creation & verification: PASS")

    print("\n--- 2. Testing ExecutionService ---")
    cmd_res = execution_service.execute_tool("run_command", {"command": "Write-Output 'ADEET_EXEC_OK'"})
    assert cmd_res["status"] == "success" and "ADEET_EXEC_OK" in cmd_res["output"], f"Command failed: {cmd_res}"
    print("ExecutionService run_command: PASS (Output:", cmd_res["output"], ")")

    print("\n--- 3. Testing Desktop Path Integrity ---")
    dt = get_desktop_dir()
    assert os.path.exists(dt), f"Desktop path {dt} does not exist"
    print(f"Desktop path verified: {dt}")

    print("\nALL BACKEND EXECUTION & ARTIFACT TESTS PASSED!")

if __name__ == "__main__":
    test_all()
