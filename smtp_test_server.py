"""Local SMTP test sink for the Infonusolutions billing app.

Proves the Reports → Bill Delivery e-mail pipeline end-to-end without real
credentials: headers, From/To, subject and every PDF attachment are written to
smtp_outbox/*.eml (open one in any mail client to inspect it).

Usage:
    pip install aiosmtpd
    python smtp_test_server.py [port]            # default 2525

Then run Django pointed at it (second shell):
    set EMAIL_HOST=127.0.0.1
    set EMAIL_PORT=2525
    set EMAIL_USE_TLS=0
    python manage.py runserver
"""
import sys
import threading
from pathlib import Path

from aiosmtpd.controller import Controller

OUTBOX = Path(__file__).parent / "smtp_outbox"
OUTBOX.mkdir(exist_ok=True)
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 2525


class Sink:
    def __init__(self):
        self.count = 0

    async def handle_DATA(self, server, session, envelope):
        self.count += 1
        path = OUTBOX / f"mail_{self.count:03d}.eml"
        path.write_bytes(envelope.content)
        rcpts = ",".join(envelope.rcpt_tos)
        print(f"[smtp] received #{self.count} -> {rcpts} "
              f"({len(envelope.content)} bytes) saved to {path}")
        return "250 Message accepted for delivery"


if __name__ == "__main__":
    ctrl = Controller(Sink(), hostname="127.0.0.1", port=PORT)
    ctrl.start()
    print(f"[smtp] listening on 127.0.0.1:{PORT} (no TLS, no auth) — outbox {OUTBOX}")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        ctrl.stop()
