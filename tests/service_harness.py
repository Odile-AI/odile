#!/usr/bin/python3
"""Start a test service on a port that is provably its own.

`free_port()` binds `127.0.0.1:0`, reads the number and closes the socket, so
between that close and the child's own bind the number belongs to nobody. Under
`make check`'s lanes another module can take it; the child then dies on
`EADDRINUSE` while a *foreign* process answers the readiness route, and a
harness that treats the first `/health` 200 as "my service is up" adopts the
stranger. Measured 2026-12-14 at commit `5617c29c`, 4-lane gate:
`test_first_visit` red `200 != 409`, green in one process.

`start_on_a_free_port` keeps the collision impossible rather than unlikely:

* **a fresh port per attempt, never reused** — `free_port()` is consulted again
  and a number already tried is refused (`_fresh_port`);
* **readiness is a 200 *and* proof of ownership** — the port's listening socket
  inode in `/proc/net/tcp` must be one of the child's own descriptors in
  `/proc/<pid>/fd`. A stranger's 200 is not readiness;
* **a dead child is retried, bounded** — `EADDRINUSE` exits the child within
  milliseconds; the poll is checked on every pass, so the start moves to a new
  port instead of adopting the answerer;
* **a start that cannot be proved fails loudly** — `ServiceStartError` names the
  service, the exit status and the ports tried, and the child's output travels
  with it.

Where `/proc` cannot answer (not this host's shape), ownership is `None` and the
fallback is the strongest proof left: the child alive at a second 200 after a
settle. It is documented, not silent.

    from service_harness import start_on_a_free_port

    self.process, self.port = start_on_a_free_port(
        lambda port: [sys.executable, str(SERVICE), "--port", str(port)],
        label="the first-visit service")
"""

from __future__ import annotations

import http.client
import os
import socket
import subprocess
import time
from pathlib import Path

#: The route a harness polls to learn that the service answers at all.
READY_PATH = "/health"
#: How long one attempt may take before it is called a failure, in seconds.
TIMEOUT = 20.0
#: How many fresh ports one start may try before it raises.
ATTEMPTS = 3
#: How often the readiness probe is repeated, in seconds.
INTERVAL = 0.02
#: TCP_LISTEN in `/proc/net/tcp`'s `st` column.
LISTEN = "0A"


class ServiceStartError(AssertionError):
    """The service did not answer on a port it demonstrably owned."""


class ChildExited(ServiceStartError):
    """The child exited before readiness — the usual `EADDRINUSE` race."""

    def __init__(self, label: str, code: int, port: int, output: str) -> None:
        self.code = code
        self.port = port
        self.output = output
        super().__init__(
            "%s exited %d on 127.0.0.1:%d%s"
            % (label, code, port,
               ("; output:\n" + output) if output.strip() else ""))


def free_port() -> int:
    """A loopback port that is free *right now* — and nobody's after the close."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def listening_inodes(port: int) -> set[str] | None:
    """The socket inodes listening on `port`, or `None` when `/proc` is absent."""
    inodes: set[str] = set()
    readable = False
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            lines = Path(table).read_text(encoding="ascii").splitlines()
        except OSError:
            continue
        readable = True
        for line in lines[1:]:
            fields = line.split()
            if len(fields) < 10 or fields[3] != LISTEN:
                continue
            try:
                number = int(fields[1].rsplit(":", 1)[1], 16)
            except (IndexError, ValueError):
                continue
            if number == port:
                inodes.add(fields[9])
    return inodes if readable else None


def owns_port(pid: int, port: int) -> bool | None:
    """Does this process hold the listening socket on `port`?

    `True`/`False` on a host with `/proc`, `None` where it cannot be read. A
    stranger's listener answers `False` even when it answers the health route.
    """
    inodes = listening_inodes(port)
    if inodes is None:
        return None
    if not inodes:
        return False
    try:
        descriptors = os.listdir("/proc/%d/fd" % pid)
    except OSError:
        return False
    for descriptor in descriptors:
        try:
            target = os.readlink("/proc/%d/fd/%s" % (pid, descriptor))
        except OSError:
            continue
        if target.startswith("socket:[") and target[len("socket:["):-1] in inodes:
            return True
    return False


def healthy(port: int, path: str = READY_PATH, timeout: float = 2.0) -> bool:
    """One readiness request. `OSError` travels: the port may not be up yet."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        response.read()
        return response.status == 200
    finally:
        connection.close()


def output_of(process: subprocess.Popen) -> str:
    """Everything the child wrote, once it has exited (never while it runs)."""
    stream = process.stdout
    if stream is None:
        return ""
    try:
        data = stream.read()
    except (OSError, ValueError):
        return ""
    if isinstance(data, bytes):
        data = data.decode("utf-8", "replace")
    return data.strip()


def stop_service(process: subprocess.Popen | None) -> None:
    """Stop a child this module started; safe to call twice."""
    if process is None:
        return
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
    if process.stdout is not None:
        try:
            process.stdout.close()
        except (OSError, ValueError):
            pass


def _fresh_port(tried: list[int]) -> int:
    """A port not among `tried`: the race is not retried on the same number."""
    for _ in range(64):
        port = free_port()
        if port not in tried:
            return port
    raise ServiceStartError(
        "the kernel kept handing back already-tried ports: %r" % (tried,))


def _probe(probe, port: int) -> bool:
    try:
        return bool(probe(port))
    except OSError:
        return False


def _wait_ready(process: subprocess.Popen, port: int, probe, timeout: float,
                label: str) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        code = process.poll()
        if code is not None:
            raise ChildExited(label, code, port, output_of(process))
        if _probe(probe, port):
            owner = owns_port(process.pid, port)
            if owner:
                return
            if owner is None:
                # No /proc on this host: the strongest proof left is a second
                # 200 after the child has had time to finish its own bind.
                time.sleep(0.2)
                if process.poll() is None and _probe(probe, port):
                    return
        time.sleep(INTERVAL)
    raise ServiceStartError(
        "%s (pid %d) answered nothing it owned on 127.0.0.1:%d within %ss: "
        "another process holds that port"
        % (label, process.pid, port, timeout))


def start_on_a_free_port(command, *, probe=None, path: str = READY_PATH,
                         timeout: float = TIMEOUT, attempts: int = ATTEMPTS,
                         label: str = "the service", **popen) -> tuple:
    """Start `command(port)` on a port it owns; return `(process, port)`.

    `command` is a callable taking the port and returning the argv. `probe` is
    an optional callable taking the port and answering whether it is ready
    (default: `GET /health` is 200). `env` may be a mapping or a callable
    taking the port (a service whose `.env` names the port). Any remaining
    keywords go to `Popen`.
    """
    if attempts < 1:
        raise ValueError("attempts must be at least 1")
    if probe is None:
        probe = lambda port: healthy(port, path)  # noqa: E731 - one default
    environment = popen.pop("env", None)
    popen.setdefault("stdout", subprocess.PIPE)
    popen.setdefault("stderr", subprocess.STDOUT)
    popen.setdefault("text", True)
    tried: list[int] = []
    failure: ChildExited | None = None
    for _ in range(attempts):
        port = _fresh_port(tried)
        tried.append(port)
        kwargs = dict(popen)
        if callable(environment):
            kwargs["env"] = environment(port)
        elif environment is not None:
            kwargs["env"] = environment
        process = subprocess.Popen(command(port), **kwargs)
        try:
            _wait_ready(process, port, probe, timeout, label)
        except ChildExited as exc:
            stop_service(process)
            failure = exc
            continue
        except BaseException:
            stop_service(process)
            raise
        return process, port
    raise ServiceStartError(
        "%s exited on every fresh port it was given (%s): %s"
        % (label, ", ".join(str(port) for port in tried), failure))
