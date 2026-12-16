#!/usr/bin/env python3
"""
PDF Exporter
Informe SEO en PDF generado con Qt (ver report_builder); ya no necesita ReportLab.
"""

from typing import Any, Dict

try:
    from .report_builder import build_report, save_report
except ImportError:   # importado como módulo suelto (exporters/ en sys.path)
    from report_builder import build_report, save_report


class PDFExporter:
    """Exporter for PDF format"""

    def export(self, results: Dict[str, Any], url: str, filepath: str) -> bool:
        try:
            save_report(build_report(results, url), "pdf", filepath)
            return True
        except Exception as e:
            print(f"Error exporting to PDF: {e}")
            return False

    def is_available(self) -> bool:
        return True
