"""Minimal PDF report builder using only the Python standard library.

The report has a title, key metrics, section rows and a vector equity chart.
It is intentionally small and dependency-free so exports work in every
deployment.
"""

import csv
import io
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal

from django.utils import timezone

from apps.paper_trading.models import PaperAccount, PaperEquitySnapshot, PaperStrategyLink
from apps.workspaces.models import Alert
from apps.workspaces.models import Workspace


def _pdf_text(value) -> str:
    text = str(value)
    safe = "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in text)
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class _PdfBuilder:
    def __init__(self):
        self.objects: list[bytes] = []

    def add(self, body: bytes) -> int:
        self.objects.append(body)
        return len(self.objects)

    def build(self, root_id: int) -> bytes:
        output = io.BytesIO()
        output.write(b"%PDF-1.4\n")
        offsets = [0]
        for index, body in enumerate(self.objects, start=1):
            offsets.append(output.tell())
            output.write(f"{index} 0 obj\n".encode("ascii"))
            output.write(body)
            output.write(b"\nendobj\n")
        xref_at = output.tell()
        output.write(f"xref\n0 {len(self.objects) + 1}\n".encode("ascii"))
        output.write(b"0000000000 65535 f \n")
        for offset in offsets[1:]:
            output.write(f"{offset:010d} 00000 n \n".encode("ascii"))
        output.write(
            (
                "trailer\n"
                f"<< /Size {len(self.objects) + 1} /Root {root_id} 0 R >>\n"
                "startxref\n"
                f"{xref_at}\n"
                "%%EOF\n"
            ).encode("ascii")
        )
        return output.getvalue()


def _equity_series(workspace: Workspace) -> list[tuple[str, float]]:
    rows = (
        PaperEquitySnapshot.objects.filter(
            account__workspace=workspace, account__archived_at__isnull=True
        )
        .values_list("recorded_for", "equity")
        .order_by("recorded_for")
    )
    totals: dict = {}
    for day, equity in rows:
        totals[day] = totals.get(day, Decimal("0")) + Decimal(str(equity))
    return [(day.isoformat(), float(value)) for day, value in sorted(totals.items())]


def _metrics(workspace: Workspace) -> list[tuple[str, str]]:
    open_alerts = Alert.objects.filter(workspace=workspace, is_resolved=False)
    links = PaperStrategyLink.objects.filter(
        account__workspace=workspace, account__archived_at__isnull=True
    )
    accounts = PaperAccount.objects.filter(workspace=workspace, archived_at__isnull=True)
    total_equity = Decimal("0")
    for account in accounts:
        latest = account.equity_snapshots.order_by("-recorded_for").first()
        if latest is not None:
            total_equity += Decimal(str(latest.equity))
        else:
            total_equity += Decimal(str(account.cash))
    return [
        ("Open alerts", str(open_alerts.count())),
        ("Open drift alerts", str(open_alerts.filter(kind="backtest_drift").count())),
        ("Active paper links", str(links.count())),
        ("Paper accounts", str(accounts.count())),
        ("Total equity", f"{total_equity:.2f}"),
    ]


def build_report_pdf(workspace: Workspace, section: str) -> bytes:
    """Build a PDF report for one section with metrics and an equity chart."""
    now = timezone.now().astimezone(dt_timezone.utc)
    metrics = _metrics(workspace)
    series = _equity_series(workspace)

    # Parse section rows from the existing CSV builder so both formats match.
    from .services import build_report_csv

    rows = list(csv.reader(io.StringIO(build_report_csv(workspace, section))))
    header = rows[0] if rows else []
    body = rows[1:26]

    ops: list[str] = []
    y = 800
    ops.append("BT /F1 18 Tf 50 %d Td (%s) Tj ET" % (y, _pdf_text("Aegis report")))
    y -= 20
    ops.append(
        "BT /F1 11 Tf 50 %d Td (%s) Tj ET"
        % (y, _pdf_text(f"Workspace: {workspace.name} | Section: {section}"))
    )
    y -= 15
    ops.append(
        "BT /F1 9 Tf 50 %d Td (%s) Tj ET"
        % (y, _pdf_text(f"Generated: {now.isoformat().replace('+00:00', 'Z')}"))
    )

    y -= 25
    ops.append("BT /F1 13 Tf 50 %d Td (%s) Tj ET" % (y, _pdf_text("Key metrics")))
    y -= 15
    for label, value in metrics:
        ops.append(
            "BT /F1 10 Tf 50 %d Td (%s) Tj ET"
            % (y, _pdf_text(f"{label}: {value}"))
        )
        y -= 13

    y -= 14
    ops.append("BT /F1 13 Tf 50 %d Td (%s) Tj ET" % (y, _pdf_text("Equity chart")))
    chart_top = y - 10
    chart_bottom = chart_top - 130
    left, right = 50, 545
    ops.append("0.5 0.5 0.5 RG 0.7 w 50 %.2f m 545 %.2f l S" % (chart_bottom, chart_bottom))
    ops.append("0.5 0.5 0.5 RG 0.7 w 50 %.2f m 50 %.2f l S" % (chart_bottom, chart_top))
    if len(series) >= 2:
        values = [value for _, value in series]
        low, high = min(values), max(values)
        span = high - low if high != low else 1.0
        max_points = 120
        if len(series) > max_points:
            step = len(series) / max_points
            points = [series[int(index * step)] for index in range(max_points)]
            if points[-1] != series[-1]:
                points.append(series[-1])
        else:
            points = series
        commands = []
        for index, (_, value) in enumerate(points):
            x = left + (right - left) * index / max(1, len(points) - 1)
            py = chart_bottom + (chart_top - chart_bottom) * (value - low) / span
            commands.append("%.2f %.2f %s" % (x, py, "m" if index == 0 else "l"))
        ops.append("0.1 0.4 0.8 RG 1.5 w " + " ".join(commands) + " S")
        ops.append(
            "BT /F1 8 Tf 50 %.2f Td (%s) Tj ET"
            % (chart_bottom - 12, _pdf_text(f"Low {low:.2f} | High {high:.2f}"))
        )
    else:
        ops.append(
            "BT /F1 9 Tf 50 %.2f Td (%s) Tj ET"
            % ((chart_top + chart_bottom) / 2, _pdf_text("Not enough equity history"))
        )

    y = chart_bottom - 35
    ops.append("BT /F1 13 Tf 50 %d Td (%s) Tj ET" % (y, _pdf_text("Section data")))
    y -= 15
    if header:
        ops.append(
            "BT /F1 8 Tf 50 %d Td (%s) Tj ET"
            % (y, _pdf_text(" | ".join(header)[:150]))
        )
        y -= 11
    for row in body:
        if y < 40:
            break
        line = " | ".join(row)[:150]
        ops.append("BT /F1 8 Tf 50 %d Td (%s) Tj ET" % (y, _pdf_text(line)))
        y -= 10

    stream = "\n".join(ops).encode("latin-1", errors="replace")
    builder = _PdfBuilder()
    catalog_id = builder.add(b"<< /Type /Catalog /Pages 2 0 R >>")
    # Reserve the pages object; its kids are filled after content is written.
    builder.add(b"")
    font_id = builder.add(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    )
    content_id = builder.add(
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n"
        + stream
        + b"\nendstream"
    )
    page_id = builder.add(
        (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        ).encode("ascii")
    )
    builder.objects[1] = (
        f"<< /Type /Pages /Kids [{page_id} 0 R] /Count 1 >>".encode("ascii")
    )
    return builder.build(catalog_id)
