from __future__ import annotations

import html
import io
from datetime import UTC, datetime
from typing import Any

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Flowable,
    Paragraph,
    SimpleDocTemplate,
    Table,
    TableStyle,
)

from app.analytics import analytics_summary
from app.business_insights import build_business_insights
from app.profiling import profile_dataframe

INK = colors.HexColor("#20372A")
MUTED = colors.HexColor("#718078")
GREEN = colors.HexColor("#2F6B4F")
PALE_GREEN = colors.HexColor("#EEF5EF")
GRID = colors.HexColor("#E2EAE3")
MAX_REPORT_COLUMNS = 60
MAX_REPORT_METRICS = 20
MAX_REPORT_INSIGHTS = 12


class _InsightChart(Flowable):
    def __init__(self, chart: dict[str, Any]) -> None:
        super().__init__()
        self.chart = chart
        self.width = 174 * mm
        self.row_height = 13 * mm
        self.height = (
            28 * mm
            if chart["type"] == "line"
            else 8 * mm + len(chart["points"]) * self.row_height
        )

    def draw(self) -> None:
        if self.chart["type"] == "line":
            self._draw_line()
        else:
            self._draw_bars()

    def _draw_line(self) -> None:
        points = self.chart["points"]
        if len(points) < 2:
            return
        canvas = self.canv
        left, right = 12 * mm, self.width - 8 * mm
        bottom, top = 10 * mm, self.height - 4 * mm
        values = [float(point["value"]) for point in points]
        minimum, maximum = min(0.0, *values), max(0.0, *values)
        value_range = maximum - minimum or 1.0
        zero_y = bottom + (0 - minimum) / value_range * (top - bottom)
        canvas.setStrokeColor(GRID)
        canvas.setLineWidth(0.6)
        canvas.line(left, zero_y, right, zero_y)

        coordinates = [
            (
                left + index / (len(points) - 1) * (right - left),
                bottom + (value - minimum) / value_range * (top - bottom),
            )
            for index, value in enumerate(values)
        ]
        canvas.setStrokeColor(GREEN)
        canvas.setLineWidth(1.7)
        for start, end in zip(coordinates, coordinates[1:]):
            canvas.line(start[0], start[1], end[0], end[1])
        canvas.setFillColor(GREEN)
        for x, y in coordinates:
            canvas.circle(x, y, 1.6 * mm, stroke=0, fill=1)

        label_stride = max(1, (len(points) - 1) // 4)
        canvas.setFont("Helvetica", 6.5)
        canvas.setFillColor(MUTED)
        for index, point in enumerate(points):
            if index % label_stride == 0 or index == len(points) - 1:
                x, _ = coordinates[index]
                canvas.drawCentredString(
                    x,
                    2 * mm,
                    _pdf_label(point["label"], 12),
                )

    def _draw_bars(self) -> None:
        points = self.chart["points"]
        if not points:
            return
        canvas = self.canv
        label_width = 42 * mm
        plot_left, plot_right = label_width, self.width - 16 * mm
        values = [float(point["value"]) for point in points]
        minimum, maximum = min(0.0, *values), max(0.0, *values)
        value_range = maximum - minimum or 1.0
        zero_x = plot_left + (0 - minimum) / value_range * (plot_right - plot_left)
        canvas.setStrokeColor(GRID)
        canvas.setLineWidth(0.5)
        canvas.line(zero_x, 3 * mm, zero_x, self.height - 3 * mm)

        canvas.setFont("Helvetica", 7)
        for index, point in enumerate(points):
            y = self.height - (index + 1) * self.row_height
            value = float(point["value"])
            value_x = plot_left + (value - minimum) / value_range * (
                plot_right - plot_left
            )
            canvas.setFillColor(MUTED)
            canvas.drawRightString(
                label_width - 2 * mm,
                y + 2 * mm,
                _pdf_label(point["label"], 23),
            )
            canvas.setFillColor(GREEN)
            canvas.rect(
                min(zero_x, value_x),
                y,
                max(0.5 * mm, abs(value_x - zero_x)),
                6 * mm,
                stroke=0,
                fill=1,
            )
            canvas.setFillColor(INK)
            canvas.drawString(
                plot_right + 2 * mm,
                y + 2 * mm,
                _pdf_label(_display(value), 12),
            )


def _text(value: Any) -> str:
    text = str(value).encode("latin-1", errors="replace").decode("latin-1")
    return html.escape(text)


def _pdf_label(value: Any, max_chars: int) -> str:
    text = str(value).encode("latin-1", errors="replace").decode("latin-1")
    if len(text) > max_chars:
        return text[: max_chars - 1] + "..."
    return text


def _display(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:,.4g}"
    return str(value)


def _table(rows: list[list[Any]], widths: list[float] | None = None) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), PALE_GREEN),
                ("TEXTCOLOR", (0, 0), (-1, 0), INK),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("LEADING", (0, 0), (-1, -1), 11),
                ("TEXTCOLOR", (0, 1), (-1, -1), INK),
                ("GRID", (0, 0), (-1, -1), 0.35, GRID),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FAFCFA")]),
            ]
        )
    )
    return table


def _insight_evidence(insight: dict[str, Any]) -> str:
    metrics = [
        metric
        for metric in insight["metrics"]
        if not isinstance(metric["value"], (dict, list))
    ][:4]
    return "<br/>".join(
        f"{_text(metric['label'])}: {_text(_display(metric['value']))}"
        f"{_text(metric['unit'] or '')}"
        for metric in metrics
    ) or "No scalar metrics available."


def _draw_page_number(canvas: Any, document: Any) -> None:
    canvas.saveState()
    canvas.setStrokeColor(GRID)
    canvas.line(18 * mm, 15 * mm, 192 * mm, 15 * mm)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(MUTED)
    canvas.drawRightString(192 * mm, 10 * mm, f"DataCraft AI Studio  ·  Page {document.page}")
    canvas.restoreState()


def build_pdf_report(dataset_name: str, version: int, frame: pd.DataFrame) -> bytes:
    profile = profile_dataframe(frame)
    summary = analytics_summary(frame)
    business_insights = build_business_insights(frame)
    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            "ReportTitle",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=22,
            leading=27,
            textColor=INK,
            alignment=TA_LEFT,
            spaceAfter=5,
        )
    )
    styles.add(
        ParagraphStyle(
            "ReportSubtitle",
            parent=styles["Normal"],
            fontSize=9,
            leading=13,
            textColor=MUTED,
            spaceAfter=14,
        )
    )
    styles.add(
        ParagraphStyle(
            "ReportSection",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=17,
            textColor=GREEN,
            spaceBefore=11,
            spaceAfter=7,
            keepWithNext=True,
        )
    )
    styles.add(
        ParagraphStyle(
            "ReportCell",
            parent=styles["BodyText"],
            fontSize=8,
            leading=10,
            textColor=INK,
            wordWrap="CJK",
        )
    )
    styles.add(
        ParagraphStyle(
            "ReportFinding",
            parent=styles["BodyText"],
            fontSize=7.5,
            leading=10,
            textColor=INK,
            wordWrap="CJK",
        )
    )
    story: list[Any] = [
        Paragraph("DataCraft AI Studio Analysis Report", styles["ReportTitle"]),
        Paragraph(
            f"{_text(dataset_name)} · Active dataset version {version} · "
            f"Generated {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}",
            styles["ReportSubtitle"],
        ),
        Paragraph("Dataset overview", styles["ReportSection"]),
    ]

    overview = [
        ["Measure", "Result", "Measure", "Result"],
        ["Rows", _display(profile["row_count"]), "Columns", _display(profile["column_count"])],
        ["Missing cells", _display(profile["missing_cells"]), "Duplicate rows", _display(profile["duplicate_rows"])],
        ["Quality score", f"{summary['quality_score']}/100", "Completeness", f"{summary['quality_components']['completeness_percent']}%"],
    ]
    story.append(_table(overview, [42 * mm, 45 * mm, 42 * mm, 45 * mm]))
    story.append(
        Paragraph(
            _text(summary["quality_components"]["formula"]),
            styles["ReportSubtitle"],
        )
    )

    story.append(Paragraph("Column profile", styles["ReportSection"]))
    columns = [
        [
            Paragraph("Column", styles["ReportCell"]),
            Paragraph("Type", styles["ReportCell"]),
            Paragraph("Role", styles["ReportCell"]),
            Paragraph("Missing", styles["ReportCell"]),
            Paragraph("Distinct", styles["ReportCell"]),
        ]
    ]
    for item in profile["columns"][:MAX_REPORT_COLUMNS]:
        columns.append(
            [
                Paragraph(_text(item["name"]), styles["ReportCell"]),
                _text(item["inferred_type"]),
                _text(item["role"]),
                _display(item["missing_count"]),
                _display(item["distinct_count"]),
            ]
        )
    story.append(_table(columns, [65 * mm, 27 * mm, 28 * mm, 27 * mm, 27 * mm]))
    if len(profile["columns"]) > MAX_REPORT_COLUMNS:
        story.append(
            Paragraph(
                f"Showing {MAX_REPORT_COLUMNS} of {len(profile['columns'])} columns.",
                styles["ReportSubtitle"],
            )
        )

    if summary["numeric_summary"]:
        story.append(Paragraph("Numeric summaries", styles["ReportSection"]))
        numeric_rows = [
            [
                Paragraph("Column", styles["ReportCell"]),
                Paragraph("Count", styles["ReportCell"]),
                Paragraph("Min", styles["ReportCell"]),
                Paragraph("Mean", styles["ReportCell"]),
                Paragraph("Median", styles["ReportCell"]),
                Paragraph("Max", styles["ReportCell"]),
            ]
        ]
        for item in summary["numeric_summary"][:MAX_REPORT_METRICS]:
            numeric_rows.append(
                [
                    Paragraph(_text(item["column"]), styles["ReportCell"]),
                    _display(item["count"]),
                    _display(item["min"]),
                    _display(item["mean"]),
                    _display(item["median"]),
                    _display(item["max"]),
                ]
            )
        story.append(
            _table(numeric_rows, [51 * mm, 23 * mm, 25 * mm, 25 * mm, 25 * mm, 25 * mm])
        )
        if len(summary["numeric_summary"]) > MAX_REPORT_METRICS:
            story.append(
                Paragraph(
                    f"Showing {MAX_REPORT_METRICS} of {len(summary['numeric_summary'])} numeric columns.",
                    styles["ReportSubtitle"],
                )
            )

    if summary["correlations"]:
        story.append(Paragraph("Strongest numeric correlations", styles["ReportSection"]))
        correlation_rows = [
            [
                Paragraph("First column", styles["ReportCell"]),
                Paragraph("Second column", styles["ReportCell"]),
                Paragraph("Pearson correlation", styles["ReportCell"]),
            ]
        ]
        for item in summary["correlations"][:MAX_REPORT_METRICS]:
            correlation_rows.append(
                [
                    Paragraph(_text(item["column_a"]), styles["ReportCell"]),
                    Paragraph(_text(item["column_b"]), styles["ReportCell"]),
                    _display(item["correlation"]),
                ]
            )
        story.append(_table(correlation_rows, [58 * mm, 58 * mm, 58 * mm]))

    if not summary["numeric_summary"] and not summary["correlations"]:
        story.append(
            Paragraph(
                "No numeric columns were available for deterministic numeric summaries or correlations.",
                styles["ReportSubtitle"],
            )
        )

    story.append(Paragraph("Business insights", styles["ReportSection"]))
    if business_insights["insights"]:
        insight_rows = [
            [
                Paragraph("Finding", styles["ReportCell"]),
                Paragraph("Priority", styles["ReportCell"]),
                Paragraph("Supporting computed metrics", styles["ReportCell"]),
            ]
        ]
        for insight in business_insights["insights"][:MAX_REPORT_INSIGHTS]:
            insight_rows.append(
                [
                    Paragraph(
                        f"<b>{_text(insight['title'])}</b><br/>{_text(insight['summary'])}",
                        styles["ReportFinding"],
                    ),
                    Paragraph(_text(insight["severity"].capitalize()), styles["ReportFinding"]),
                    Paragraph(_insight_evidence(insight), styles["ReportFinding"]),
                ]
            )
        story.append(_table(insight_rows, [79 * mm, 24 * mm, 73 * mm]))
        for insight in business_insights["insights"][:MAX_REPORT_INSIGHTS]:
            chart = insight.get("chart")
            points = chart.get("points", []) if chart else []
            if not chart or len(points) < 2:
                continue
            story.append(
                Paragraph(
                    f"{_text(insight['title'])} · {_text(chart['y_label'])} by "
                    f"{_text(chart['x_label'])}",
                    styles["ReportCell"],
                )
            )
            story.append(_InsightChart(chart))
        for limitation in business_insights["limitations"]:
            story.append(
                Paragraph(f"• {_text(limitation)}", styles["ReportSubtitle"])
            )
    else:
        story.append(
            Paragraph(
                "No business findings could be calculated from the available fields.",
                styles["ReportSubtitle"],
            )
        )

    output = io.BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=21 * mm,
        title=f"DataCraft AI Studio analysis report - {dataset_name.encode('latin-1', errors='replace').decode('latin-1')}",
        author="DataCraft AI Studio",
    )
    document.build(
        story,
        onFirstPage=_draw_page_number,
        onLaterPages=_draw_page_number,
    )
    return output.getvalue()
