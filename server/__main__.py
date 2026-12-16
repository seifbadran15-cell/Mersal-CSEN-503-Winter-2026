"""
__main__.py — start the server with:   python -m server
Owner: Member 1

1. Finds this laptop's IP address on the Wi-Fi / hotspot.
2. Prints the address + a QR code, so phones can join by scanning it.
3. Starts uvicorn on 0.0.0.0:3000 (all network cards).
"""
import logging
import socket
import sys

import uvicorn

from server import config


def local_ip() -> str:
    """The IP address other devices on the network should use to reach us.

    Trick: "connecting" a UDP socket sends no packet, but makes the operating
    system choose the network card it would use — and that card's address is
    our LAN address (e.g. 192.168.43.20)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return socket.gethostbyname(socket.gethostname())
    finally:
        sock.close()


def print_banner(url: str) -> None:
    print("\n" + "=" * 60)
    print("  Mersal (مرسال) server is running")
    print(f"  Phones open:     {url}")
    print(f"  Dashboard:       {url}/dashboard")
    print("  Stop with Ctrl+C")
    print("=" * 60)
    try:
        import qrcode
        qr = qrcode.QRCode(border=1)
        qr.add_data(url)
        qr.print_ascii(invert=True)
    except Exception:          # QR code is a nice extra — never fail because of it
        print("  (install 'qrcode' to see a QR code here)")
    sys.stdout.flush()


def main() -> None:
    # Windows terminals may not be UTF-8: never crash on Arabic text or emoji in the log.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    url = f"http://{local_ip()}:{config.PORT}"
    print_banner(url)
    uvicorn.run("server.app:app", host=config.HOST, port=config.PORT,
                log_level="warning",        # keep the terminal readable for the demo
                ws_ping_interval=20, ws_ping_timeout=20)


if __name__ == "__main__":
    main()
