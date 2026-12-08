import os
import threading
from pathlib import Path

from claude_chats.config import load_config
from claude_chats.favorites import FavoriteStore
from claude_chats.library import Library
from claude_chats.server import make_server


def main() -> None:
    config = load_config(Path(__file__).resolve().parent / ".env", os.environ)
    library = Library(config.projects_dir, Path.home())
    threading.Thread(target=library.warm, daemon=True).start()
    server = make_server(config, library, FavoriteStore(config.favorites_file))
    host = "localhost" if config.host in ("127.0.0.1", "0.0.0.0") else config.host
    print(f"claude-chats em http://{host}:{server.server_address[1]}  (lendo {config.projects_dir})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
