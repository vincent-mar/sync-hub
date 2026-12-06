"""Start the single-user loopback application."""

import argparse
from pathlib import Path
import secrets
import socket
import webbrowser

import uvicorn

from ..state import State, default_state
from .server import create_app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, default=default_state())
    parser.add_argument("--browse-root", type=Path, default=Path.home())
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    with socket.socket() as server_socket:
        server_socket.bind(("127.0.0.1", 0))
        server_socket.listen()
        port = server_socket.getsockname()[1]
        ticket = secrets.token_urlsafe(32)
        app = create_app(State(args.state), port=port, ticket=ticket, browse_root=args.browse_root)
        url = f"http://127.0.0.1:{port}/#ticket={ticket}"
        print(url, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        config = uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False, proxy_headers=False)
        uvicorn.Server(config).run(sockets=[server_socket])


if __name__ == "__main__":
    main()
