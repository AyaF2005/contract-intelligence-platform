import io

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)

from app.documents.shapes import utc_now
from app.schemas.approval_review import ApprovalIssue, ApprovalReviewResponse

RECOMMENDATION_LABELS = {
    "ready": "STRONGLY RECOMMENDED",
    "conditional": "CONDITIONAL APPROVAL",
    "not_ready": "NOT RECOMMENDED",
}

DECISION_LABELS = {
    "approve": "Approved",
    "request_changes": "Changes Requested",
    "reject": "Rejected",
}

INK = colors.HexColor("#1a1a1a")
MUTED = colors.HexColor("#595959")
RULE = colors.HexColor("#1a1a1a")


def _severity_label(severity: str) -> str:
    return severity.capitalize()


def _issue_subtitle(issue: ApprovalIssue, is_blocking: bool) -> str:
    if issue.finding_type == "missing_protection":
        return f"Missing {issue.category} protection"
    if issue.finding_type == "missing_clause":
        return f"Missing {issue.category} clause"
    return "Approval blocked until resolved" if is_blocking else "Recommended before approval"


def _issue_block(story: list, issue: ApprovalIssue, is_blocking: bool, styles: dict) -> None:
    header = f"{issue.category} &mdash; {_severity_label(issue.severity)} severity"
    if issue.page_number is not None:
        header += f" &middot; Page {issue.page_number}"
    story.append(Paragraph(header, styles["issue_title"]))
    story.append(Paragraph(_issue_subtitle(issue, is_blocking), styles["issue_subtitle"]))
    if issue.evidence:
        story.append(Paragraph(f"&ldquo;{issue.evidence}&rdquo;", styles["evidence"]))
    story.append(Spacer(1, 0.16 * inch))


def generate_approval_package_pdf(
    contract_name: str,
    context: ApprovalReviewResponse,
) -> bytes:
    """A real, honest PDF export of exactly what the Approval Review page
    shows - no content here that isn't also visible on that page."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        topMargin=0.85 * inch,
        bottomMargin=0.85 * inch,
        leftMargin=0.85 * inch,
        rightMargin=0.85 * inch,
    )

    base = getSampleStyleSheet()["Normal"]
    styles = {
        "wordmark": ParagraphStyle(
            "wordmark", parent=base, fontName="Times-Bold", fontSize=10,
            textColor=INK, leading=12, spaceAfter=0,
        ),
        "title": ParagraphStyle(
            "title", parent=base, fontName="Times-Bold", fontSize=22,
            textColor=INK, leading=26, spaceAfter=2,
        ),
        "contract_name": ParagraphStyle(
            "contract_name", parent=base, fontName="Times-Roman", fontSize=13,
            textColor=INK, leading=16,
        ),
        "meta": ParagraphStyle(
            "meta", parent=base, fontName="Times-Italic", fontSize=9,
            textColor=MUTED, leading=12,
        ),
        "heading": ParagraphStyle(
            "heading", parent=base, fontName="Times-Bold", fontSize=13,
            textColor=INK, leading=16, spaceBefore=4, spaceAfter=8,
        ),
        "body": ParagraphStyle(
            "body", parent=base, fontName="Times-Roman", fontSize=10.5,
            textColor=INK, leading=15,
        ),
        "recommendation": ParagraphStyle(
            "recommendation", parent=base, fontName="Times-Bold", fontSize=13,
            textColor=INK, leading=16, spaceAfter=6,
        ),
        "issue_title": ParagraphStyle(
            "issue_title", parent=base, fontName="Times-Bold", fontSize=11,
            textColor=INK, leading=14,
        ),
        "issue_subtitle": ParagraphStyle(
            "issue_subtitle", parent=base, fontName="Times-Roman", fontSize=9.5,
            textColor=MUTED, leading=13,
        ),
        "evidence": ParagraphStyle(
            "evidence", parent=base, fontName="Times-Italic", fontSize=9.5,
            textColor=MUTED, leading=13, leftIndent=12, spaceBefore=3,
        ),
    }

    story = []

    # Letterhead
    story.append(Paragraph("CONTRACT AI", styles["wordmark"]))
    story.append(Spacer(1, 0.08 * inch))
    story.append(HRFlowable(width="100%", thickness=1, color=RULE, spaceAfter=16))
    story.append(Paragraph("Approval Package", styles["title"]))
    story.append(Paragraph(contract_name, styles["contract_name"]))
    story.append(Paragraph(f"Generated {utc_now().strftime('%B %d, %Y at %H:%M UTC')}", styles["meta"]))
    story.append(Spacer(1, 0.3 * inch))

    # Recommendation
    story.append(Paragraph("AI Recommendation", styles["heading"]))
    if context.recommendation is not None:
        label = RECOMMENDATION_LABELS.get(context.recommendation, context.recommendation)
        story.append(Paragraph(label, styles["recommendation"]))
        story.append(Paragraph(context.explanation or "", styles["body"]))
    else:
        story.append(
            Paragraph("Not yet available - risk analysis hasn't run for this contract yet.", styles["body"])
        )
    story.append(Spacer(1, 0.1 * inch))
    story.append(
        Paragraph(
            f"Decision Readiness: {context.readiness.percent}% "
            f"({sum(1 for i in context.readiness.checklist if i.complete)} of "
            f"{len(context.readiness.checklist)} requirements satisfied)",
            styles["body"],
        )
    )
    story.append(Spacer(1, 0.05 * inch))
    for item in context.readiness.checklist:
        marker = "\u2713" if item.complete else "\u2717"
        story.append(Paragraph(f"{marker}&nbsp;&nbsp;{item.label}", styles["body"]))
    story.append(Spacer(1, 0.3 * inch))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#d1d1d1"), spaceAfter=16))

    # Blocking issues
    story.append(Paragraph(f"Blocking Issues ({len(context.blocking_issues)})", styles["heading"]))
    if context.blocking_issues:
        for issue in context.blocking_issues:
            _issue_block(story, issue, True, styles)
    else:
        story.append(Paragraph("No blocking issues remain.", styles["body"]))
    story.append(Spacer(1, 0.2 * inch))

    # Attention required
    story.append(Paragraph(f"Attention Required ({len(context.attention_issues)})", styles["heading"]))
    if context.attention_issues:
        for issue in context.attention_issues:
            _issue_block(story, issue, False, styles)
    else:
        story.append(Paragraph("None.", styles["body"]))
    story.append(Spacer(1, 0.2 * inch))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#d1d1d1"), spaceAfter=16))

    # Review activity
    story.append(Paragraph("Review Activity", styles["heading"]))
    if context.processing_timeline:
        completed = context.processing_timeline[-1].timestamp.strftime("%b %d, %Y %H:%M UTC")
        story.append(Paragraph(f"AI Analysis Completed: {completed}", styles["body"]))
    last_review = (
        context.history[0].decided_at.strftime("%b %d, %Y %H:%M UTC") if context.history else "Not reviewed"
    )
    status = DECISION_LABELS.get(context.history[0].decision.value, "Pending") if context.history else "Pending"
    story.append(Paragraph(f"Last Human Review: {last_review}", styles["body"]))
    story.append(Paragraph(f"Approval Status: {status}", styles["body"]))
    story.append(Paragraph(f"Open Blocking Issues: {len(context.blocking_issues)}", styles["body"]))
    story.append(Spacer(1, 0.2 * inch))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#d1d1d1"), spaceAfter=16))

    # Decision history
    story.append(Paragraph("Decision History", styles["heading"]))
    if context.history:
        for record in context.history:
            timestamp = record.decided_at.strftime("%b %d, %Y %H:%M UTC")
            decision_label = DECISION_LABELS.get(record.decision.value, record.decision.value)
            story.append(
                Paragraph(f"<b>{timestamp}</b> &mdash; {decision_label} by {record.decided_by}", styles["body"])
            )
            story.append(Paragraph(record.reason, styles["meta"]))
            story.append(Spacer(1, 0.12 * inch))
    else:
        story.append(Paragraph("No decisions have been recorded yet.", styles["body"]))

    doc.build(story)
    return buffer.getvalue()

    