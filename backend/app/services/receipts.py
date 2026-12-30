from io import BytesIO

from reportlab.lib.pagesizes import A5
from reportlab.pdfgen.canvas import Canvas

from app.models import Payment
from app.services.fines import local_time


def build(payment: Payment) -> bytes:
    fine = payment.fine
    violation = fine.violation
    completed = payment.completed_at or payment.created_at
    rows = [
        ("Receipt", payment.transaction_reference),
        ("Fine", fine.reference or "-"),
        ("Vehicle", violation.vehicle.display_number if violation.vehicle else "-"),
        ("Violation", violation.violation_type.name),
        ("Paid by", fine.owner.full_name),
        ("Method", payment.method.capitalize()),
        ("Date", local_time(completed).strftime("%d/%m/%Y %H:%M")),
        ("Status", payment.status.capitalize()),
        ("Amount", f"LKR {payment.amount:,.2f}"),
    ]
    buffer = BytesIO()
    pdf = Canvas(buffer, pagesize=A5)
    pdf.setTitle(f"Receipt {payment.transaction_reference}")
    _, height = A5
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(40, height - 60, "Traffic fine payment receipt")
    y = height - 100
    for label, value in rows:
        pdf.setFont("Helvetica", 9)
        pdf.drawString(40, y, label)
        pdf.setFont("Helvetica-Bold", 10)
        pdf.drawString(130, y, value[:45])
        y -= 22
    pdf.setFont("Helvetica", 8)
    pdf.drawString(40, 40, "Prototype receipt from a simulated payment. Not a legal document.")
    pdf.save()
    return buffer.getvalue()
