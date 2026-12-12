"""Run the microserver and subclient together on this machine."""
from argparse import ArgumentParser
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from subprocess import Popen
from sys import executable
from time import monotonic, sleep
import socket
import webbrowser

from microserver.variables import HTTP_PORT as MICRO_PORT
from subclient.variables import HTTP_PORT as WEB_PORT


def ready(process, port, route, timeout=90):
    deadline = monotonic() + timeout
    while process.poll() is None and monotonic() < deadline:
        connection = HTTPConnection("127.0.0.1", port, timeout=1)
        try:
            connection.request("GET", route)
            if connection.getresponse().status == 200:
                return
        except (OSError, HTTPException):
            pass
        finally:
            connection.close()
        sleep(.25)
    raise SystemExit(f"Cannot start local service on port {port}. See messages above.")


def main():
    parser = ArgumentParser(description=__doc__)
    folders = parser.add_mutually_exclusive_group()
    folders.add_argument("--demo", action="store_true", help="Use the 20 RU/IT research articles")
    folders.add_argument("--documents", type=Path, help="Folder with your UTF-8 HTML documents")
    parser.add_argument("--open", action="store_true", help="Open the website in your browser")
    parser.add_argument("--micro-port", type=int, default=MICRO_PORT)
    parser.add_argument("--port", type=int, default=WEB_PORT)
    args = parser.parse_args()

    if args.micro_port == args.port:
        parser.error("Choose different ports for the two services.")
    for port in (args.micro_port, args.port):
        if not 0 < port < 65536:
            parser.error("Port numbers must be between 1 and 65535.")
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                parser.error(f"Port {port} is not available. Use --port and --micro-port.")
    root = Path(__file__).resolve().parent
    micro = [executable, "-B", "main.py", "--port", str(args.micro_port)]
    if args.demo:
        micro.append("--demo")
    elif args.documents:
        micro.extend(["--documents", str(args.documents.resolve())])
    web = [executable, "-B", "main.py", "--port", str(args.port), "--micro-port", str(args.micro_port)]
    processes = []
    try:
        processes.append(Popen(micro, cwd=root / "microserver"))
        ready(processes[0], args.micro_port, "/status")
        processes.append(Popen(web, cwd=root / "subclient"))
        ready(processes[1], args.port, "/site/")
        if args.open:
            webbrowser.open(f"http://127.0.0.1:{args.port}/site/")
        while all(p.poll() is None for p in processes):
            sleep(.5)
        raise SystemExit("One service stopped unexpectedly.")
    except KeyboardInterrupt:
        pass
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
            process.wait()


if __name__ == "__main__":
    main()
