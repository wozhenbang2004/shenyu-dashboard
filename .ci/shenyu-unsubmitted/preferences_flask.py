import json
import sys
from pathlib import Path

from flask import Flask, request
from werkzeug.serving import make_server

app = Flask(__name__)


@app.get("/preferences")
def preferences():
    locale = request.cookies.get("locale", "<missing>")
    theme = request.cookies.get("theme", "<missing>")
    print(json.dumps({"cookie": request.headers.get("Cookie"), "locale": locale, "theme": theme}), flush=True)
    return f"{locale}/{theme}", 200, {"Content-Type": "text/plain"}


server = make_server("127.0.0.1", 0, app)
Path(sys.argv[1]).write_text(str(server.server_port))
server.serve_forever()
