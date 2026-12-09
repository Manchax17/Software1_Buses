"""Diagnóstico del envío de correo. Ejecutar desde backend/:

    python scripts/probar_smtp.py destino@gmail.com

Muestra qué configuración está leyendo realmente el backend (sin la contraseña),
prueba la conexión, el login y envía un correo de prueba, imprimiendo el error exacto.
"""

import os
import smtplib
import sys
from email.message import EmailMessage

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from compartido.config import settings as s  # noqa: E402

destino = sys.argv[1] if len(sys.argv) > 1 else None

print("=== Configuración que lee el backend ===")
print("directorio actual :", os.getcwd())
for ruta in (".env", "../.env"):
    print(f"existe {ruta:8}:", os.path.exists(ruta))
print("SMTP_HOST         :", s.smtp_host)
print("SMTP_PORT         :", s.smtp_port)
print("SMTP_USER         :", s.smtp_user or "(vacío)")
print("SMTP_PASSWORD     :", f"{len(s.smtp_password)} caracteres" if s.smtp_password else "(vacía)")
print("SMTP_FROM         :", s.smtp_from)
print("SMTP_STARTTLS     :", s.smtp_starttls)
print("SMTP_SSL          :", s.smtp_ssl)
print("variables de shell:", [k for k in os.environ if k.upper().startswith("SMTP_")] or "ninguna")

if not destino:
    sys.exit("\nAgrega un destino: python scripts/probar_smtp.py correo@gmail.com")

print("\n=== Prueba de envío ===")
try:
    cls = smtplib.SMTP_SSL if s.smtp_ssl else smtplib.SMTP
    with cls(s.smtp_host, s.smtp_port, timeout=15) as srv:
        print("1. conexión OK")
        if s.smtp_starttls and not s.smtp_ssl:
            srv.starttls()
            print("2. STARTTLS OK")
        if s.smtp_user:
            srv.login(s.smtp_user, s.smtp_password)
            print("3. login OK")
        msg = EmailMessage()
        msg["Subject"] = "Prueba SMTP - TransPamplonA"
        msg["From"] = s.smtp_from
        msg["To"] = destino
        msg.set_content("Si lees esto, el envío SMTP funciona.")
        rechazados = srv.send_message(msg)
        print("4. mensaje aceptado por el servidor. Rechazados:", rechazados or "ninguno")
    print("\nListo. Revisa la bandeja y spam de", destino)
except Exception as exc:  # noqa: BLE001
    print(f"\nFALLÓ: {type(exc).__name__}: {exc}")