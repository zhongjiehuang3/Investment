"""One Investment process, two request threads and a thread-local idle DB connection."""

import io
import json
import re
import time
import os
from pathlib import Path
import socket
import struct
import sys
import threading
from urllib.parse import unquote


_timing = threading.local()


def _finish(stage, start, status=0, error=""):
    """Send only the entry ID and numeric timing over loopback, with no retry."""
    request_id = getattr(_timing, "request_id", "")
    if not request_id:
        return
    elapsed = (time.monotonic_ns() - start) / 1_000_000
    try:
        packet = json.dumps({"id": request_id, "span": stage, "ms": elapsed,
                             "at": int(time.time() * 1000 - elapsed), "status": status, "error": error})
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
            out.setblocking(False)
            out.sendto(packet.encode("ascii"), ("127.0.0.1", 19429))
    except OSError:
        pass


def _time_db_queries():
    try:
        from pymysql.connections import Connection
    except ImportError:
        return
    query = Connection.query

    def timed(self, *args, **kwargs):
        if not getattr(_timing, "request_id", ""):
            return query(self, *args, **kwargs)
        start = time.monotonic_ns()
        try:
            result = query(self, *args, **kwargs)
        except Exception:
            _finish("mysql", start, error="database")
            raise
        _finish("mysql", start)
        return result

    Connection.query = timed


def read_bytes(source, limit=16_384):
    (size,) = struct.unpack(">I", source.read(4))
    if size > limit:
        raise ValueError("Oversized servlet field")
    data = source.read(size)
    if len(data) != size:
        raise ValueError("Incomplete servlet request")
    return data


def write_bytes(output, value):
    output.write(struct.pack(">I", len(value)))
    output.write(value)


def run(source, output, application):
    fields = (
        "REQUEST_METHOD", "PATH_INFO", "QUERY_STRING", "REMOTE_ADDR", "HTTP_HOST",
        "HTTP_COOKIE", "HTTP_ORIGIN", "HTTP_X_CSRF_TOKEN", "HTTP_X_REAL_IP", "CONTENT_TYPE",
    )
    environ = {field: read_bytes(source).decode("utf-8") for field in fields}
    body = read_bytes(source, 73_000)
    environ["PATH_INFO"] = unquote(environ["PATH_INFO"])
    environ["CONTENT_LENGTH"] = str(len(body))
    environ["wsgi.input"] = io.BytesIO(body)
    if not environ["HTTP_X_REAL_IP"]:
        del environ["HTTP_X_REAL_IP"]
    response = []

    def respond(status, headers):
        response.extend((int(status.split()[0]), headers))

    address, _, entry = environ["REMOTE_ADDR"].partition("|")
    environ["REMOTE_ADDR"] = address
    _timing.request_id = entry if re.fullmatch("[a-f0-9]{32}", entry) else ""
    start = time.monotonic_ns()
    try:
        payload = b"".join(application(environ, respond))
    finally:
        status = response[0] if response else 0
        _finish("python", start, status, "exception" if not status else "http" if status >= 400 else "")
        _timing.request_id = ""
    status, headers = response
    output.write(struct.pack(">II", status, len(headers)))
    for name, value in headers:
        write_bytes(output, name.encode("utf-8"))
        write_bytes(output, value.encode("utf-8"))
    write_bytes(output, payload)


def serve(listener, application):
    def accept_requests():
        while True:
            client, _ = listener.accept()
            with client:
                client.settimeout(25)
                try:
                    with client.makefile("rb") as source, client.makefile("wb") as output:
                        run(source, output, application)
                        output.flush()
                except Exception as error:
                    # Close this request without replaying it or logging its contents.
                    print("Investment frame failed:", type(error).__name__, file=sys.stderr)

    threading.Thread(target=accept_requests, daemon=True).start()
    accept_requests()


if __name__ == "__main__":
    sys.path.insert(0, str(Path(sys.argv[1]).resolve(strict=True)))
    from server import application

    import mysql_store

    mysql_store.REUSE_WEB_CONNECTION = True
    _time_db_queries()
    if sys.argv[2:] == ["--socket"]:
        if os.getenv("LISTEN_PID") != str(os.getpid()) or os.getenv("LISTEN_FDS") != "1":
            raise SystemExit("Expected the Investment systemd socket")
        with socket.socket(fileno=3) as listener:
            listener.set_inheritable(False)
            if listener.family != socket.AF_UNIX or listener.type != socket.SOCK_STREAM:
                raise SystemExit("Expected a listening Unix socket")
            serve(listener, application)
    else:
        # Offline test harness.
        source, output = sys.stdin.buffer, sys.stdout.buffer
        sys.stdout = sys.stderr
        while source.peek(1):
            run(source, output, application)
            output.flush()
