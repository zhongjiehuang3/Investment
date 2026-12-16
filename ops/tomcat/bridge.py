"""One Investment process, two request threads and a thread-local idle DB connection."""

import io
import os
from pathlib import Path
import socket
import struct
import sys
import threading
from urllib.parse import unquote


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

    payload = b"".join(application(environ, respond))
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
