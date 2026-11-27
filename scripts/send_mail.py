import base64
from email.message import EmailMessage

from app.config import settings
from app.services.mailing import _get_gmail_service

required_vars = [
    "GMAIL_CLIENT_ID",
    "GMAIL_CLIENT_SECRET",
    "GMAIL_REFRESH_TOKEN",
    "GMAIL_SENDER",
]
missing = [var for var in required_vars if not getattr(settings, var)]
if missing:
    raise RuntimeError(f"Faltan variables de entorno: {', '.join(missing)}")

recipient = "fragajulian96@gmail.com"

msg = EmailMessage()
msg["Subject"] = "Prueba local Gmail API - Módulo Habitar"
msg["From"] = settings.GMAIL_SENDER
msg["To"] = recipient
msg.set_content("Prueba de envío Gmail API desde entorno local.")

raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
_get_gmail_service().users().messages().send(
    userId="me",
    body={"raw": raw},
).execute()
print("Correo enviado correctamente.")