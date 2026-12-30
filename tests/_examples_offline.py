"""Run an example and its Python children with external sockets and DNS blocked."""
import ipaddress
import runpy
import socket
import subprocess
import sys
from pathlib import Path


def block_external():
    connect, resolve = socket.socket.connect, socket.getaddrinfo

    def check(host):
        if host == 'localhost':
            return
        try:
            if ipaddress.ip_address(host).is_loopback:
                return
        except ValueError:
            pass
        raise OSError('test blocked external socket/DNS')

    def guarded_connect(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            check(address[0])
        return connect(sock, address)

    def guarded_resolve(host, *args, **kwargs):
        check(host)
        return resolve(host, *args, **kwargs)

    socket.socket.connect = guarded_connect
    socket.getaddrinfo = guarded_resolve


if __name__ == '__main__':
    block_external()
    original = subprocess.Popen
    guard = str(Path(__file__).resolve())

    class OfflineProcess(original):
        def __init__(self, args, *a, **kw):
            if isinstance(args, list) and args[0] == sys.executable:
                args = [sys.executable, guard, *args[1:]]
            super().__init__(args, *a, **kw)

    subprocess.Popen = OfflineProcess
    sys.argv = sys.argv[1:]
    if sys.argv[0] == '-m':
        sys.argv = sys.argv[1:]
        runpy.run_module(sys.argv[0], run_name='__main__', alter_sys=True)
    elif sys.argv[0] == '-c':
        exec(sys.argv[1], {'__name__': '__main__'})
    else:
        runpy.run_path(sys.argv[0], run_name='__main__')

# Imported by the three example test modules, so even newly added cases fail closed.
import pytest


@pytest.fixture(autouse=True)
def offline_network(monkeypatch):
    connect, resolve = socket.socket.connect, socket.getaddrinfo
    block_external()
    guarded_connect, guarded_resolve = socket.socket.connect, socket.getaddrinfo
    socket.socket.connect, socket.getaddrinfo = connect, resolve
    monkeypatch.setattr(socket.socket, 'connect', guarded_connect)
    monkeypatch.setattr(socket, 'getaddrinfo', guarded_resolve)
    original = subprocess.Popen
    guard = str(Path(__file__).resolve())

    class OfflineProcess(original):
        def __init__(self, args, *a, **kw):
            if isinstance(args, list) and args[0] == sys.executable:
                args = [sys.executable, guard, *args[1:]]
            super().__init__(args, *a, **kw)

    monkeypatch.setattr(subprocess, 'Popen', OfflineProcess)
