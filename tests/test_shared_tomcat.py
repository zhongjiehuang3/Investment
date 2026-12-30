"""Exercise the systemd-style listener against an isolated Investment database."""

import concurrent.futures
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import storage


class SharedTomcat(unittest.TestCase):
    def test_single_listener_handles_interleaved_requests_and_bad_frame(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as temp:
            path = str(Path(temp) / "test.sock")
            with patch.dict(os.environ, {"INV_DB": str(Path(temp) / "test.sqlite")}):
                os.environ.pop("INV_MYSQL_CONFIG", None)
                os.environ.pop("INV_NODE_ID", None)
                storage.initialize()
                with socket.socket(socket.AF_UNIX) as listener:
                    listener.bind(path)
                    listener.listen(8)
                    # systemd also keeps its copy of the listening socket open.
                    self.addCleanup(listener.dup().close)
                    fd = listener.fileno()
                    command = """import os, sys
os.dup2(int(sys.argv[1]), 3)
os.set_inheritable(3, True)
os.environ.update(LISTEN_PID=str(os.getpid()), LISTEN_FDS="1")
os.execv(sys.executable, [sys.executable, "-I", "-B", *sys.argv[2:]])"""
                    proc = subprocess.Popen(
                        [
                            sys.executable,
                            "-I",
                            "-B",
                            "-c",
                            command,
                            str(fd),
                            str(storage.ROOT / "ops/tomcat/bridge.py"),
                            str(storage.ROOT),
                            "--socket",
                        ],
                        pass_fds=(fd,),
                        stderr=subprocess.PIPE,
                    )
                try:

                    def request(uri, peer="127.0.0.1"):
                        with socket.socket(socket.AF_UNIX) as client:
                            client.settimeout(8)
                            client.connect(path)
                            if uri is None:
                                client.sendall(struct.pack(">I", 1000000000))
                                return client.recv(1)
                            fields = [
                                "GET",
                                uri,
                                "",
                                peer,
                                "investment.zhongjiehuang.com",
                                "inv_session=invalid",
                                "",
                                "",
                                "",
                                "",
                                "",
                            ]
                            client.sendall(
                                b"".join(struct.pack(">I", len(x)) + x.encode() for x in fields)
                            )
                            with client.makefile("rb") as stream:

                                def number():
                                    return struct.unpack(">I", stream.read(4))[0]

                                def field():
                                    return stream.read(number())

                                status = number()
                                headers = dict((field(), field()) for _ in range(number()))
                                self.assertEqual(headers[b"Cache-Control"], b"private, no-store")
                                payload = json.loads(field())
                                self.assertEqual(stream.read(1), b"")
                                return status, payload

                    self.assertEqual(request("/api/session")[0], 200)
                    self.assertEqual(request("/api/session", "127.0.0.1|" + "a" * 32)[0], 200)
                    self.assertEqual(request(None), b"")
                    with concurrent.futures.ThreadPoolExecutor(2) as pool:
                        responses = list(
                            pool.map(request, ["/api/session", "/api/state", "/healthz"] * 5)
                        )
                    for session, state, health in zip(
                        responses[::3], responses[1::3], responses[2::3]
                    ):
                        self.assertEqual(session[0], 200)
                        self.assertFalse(session[1]["authenticated"])
                        self.assertEqual(state[0], 401)
                        self.assertEqual(health[0], 200)
                        self.assertTrue(health[1]["ok"])
                    self.assertIsNone(proc.poll())
                finally:
                    proc.terminate()
                    _, errors = proc.communicate(timeout=5)
                    if proc.returncode > 0:
                        self.fail(errors.decode())
