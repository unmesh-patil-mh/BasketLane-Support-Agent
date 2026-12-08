"""Entry point for the Basket Lane — Support Desk local web demonstration."""
from __future__ import annotations

import os

from web import create_app

app = create_app()

if __name__ == "__main__":
    host = os.environ.get("FLASK_HOST", "127.0.0.1")
    port = int(os.environ.get("FLASK_PORT", "5000"))
    print(f"Basket Lane — Support Desk running at http://{host}:{port}")
    app.run(host=host, port=port, debug=False)
