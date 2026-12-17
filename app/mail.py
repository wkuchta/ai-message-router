"""SMTP side effect. Only the server knows the envelope and the Reply-To value."""
import smtplib
from email.message import EmailMessage
from email.utils import formatdate
from uuid import UUID

from .schema import SendEmailArgs, Ticket
from .settings import Settings


def connection(settings: Settings):
    return smtplib.SMTP(settings.smtp_host, settings.smtp_port,
                        local_hostname="router.example.com", timeout=settings.smtp_timeout)


def check_smtp(settings: Settings) -> bool:
    with connection(settings) as smtp:
        return smtp.noop()[0] == 250


def send_email(args: SendEmailArgs, ticket: Ticket, request_id: UUID, settings: Settings) -> str:
    recipient = f"{args.department}@example.com"
    mail = EmailMessage()
    mail["From"] = "router@example.com"
    mail["To"] = recipient
    mail["Reply-To"] = ticket.email
    mail["Date"] = formatdate(localtime=False, usegmt=True)
    mail["Message-ID"] = f"<{request_id}@router.example.com>"
    mail["X-Request-ID"] = str(request_id)
    mail["Subject"] = f"[Router] {request_id}"
    mail.set_content(ticket.message, charset="utf-8", cte="base64")
    # Once DATA is accepted, a failed QUIT must not trigger another delivery.
    smtp = connection(settings)
    try:
        smtp.send_message(mail, from_addr="router@example.com", to_addrs=[recipient])
    finally:
        smtp.close()
    return recipient
