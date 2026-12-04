import pandas as pd
from reportlab.platypus import Paragraph, Table

from app import reports


def test_pdf_report_includes_deterministic_business_insights(monkeypatch):
    captured_tables = []
    captured_charts = []
    original_table = reports._table
    original_chart = reports._InsightChart

    def capture_table(rows, widths=None):
        table = original_table(rows, widths)
        captured_tables.append(table)
        return table

    class CaptureInsightChart(original_chart):
        def __init__(self, chart):
            captured_charts.append(chart)
            super().__init__(chart)

    monkeypatch.setattr(reports, "_table", capture_table)
    monkeypatch.setattr(reports, "_InsightChart", CaptureInsightChart)
    frame = pd.DataFrame(
        {
            "order_date": ["2025-01-02", "2025-02-02"],
            "region": ["West", "East"],
            "revenue": [120, 80],
            "profit": [30, 10],
        }
    )

    pdf = reports.build_pdf_report("Quarterly orders", 3, frame)

    assert pdf.startswith(b"%PDF-")

    def plain_text(value):
        if isinstance(value, Paragraph):
            return value.getPlainText()
        if isinstance(value, (list, tuple)):
            return " ".join(plain_text(item) for item in value)
        return str(value)

    insight_table = next(
        table
        for table in captured_tables
        if isinstance(table, Table)
        and plain_text(table._cellvalues[0][0]) == "Finding"
        and plain_text(table._cellvalues[0][2]) == "Supporting computed metrics"
    )
    finding_cells = [
        plain_text(cell)
        for row in insight_table._cellvalues[1:]
        for cell in row
    ]
    assert any("Aggregate profit margin" in cell for cell in finding_cells)
    assert any("Total profit: 40" in cell for cell in finding_cells)
    assert {chart["type"] for chart in captured_charts} == {"line", "bar"}
    assert any(
        chart["x_label"] == "Month"
        and chart["points"] == [
            {"label": "2025-01", "value": 120},
            {"label": "2025-02", "value": 80},
        ]
        for chart in captured_charts
    )
    assert any(chart["x_label"] == "region" for chart in captured_charts)
