import json
import sys
from pathlib import Path

from flask import Flask, request
from werkzeug.serving import WSGIRequestHandler, make_server

app = Flask(__name__)


class PreferenceRequestHandler(WSGIRequestHandler):
    def make_environ(self):
        environ = super().make_environ()
        environ["scenario.cookie_fields"] = self.headers.get_all("Cookie", [])
        environ["scenario.trace_fields"] = self.headers.get_all("X-Preference-Trace", [])
        return environ


@app.get("/preferences/<scenario>")
def preferences(scenario):
    locale = request.cookies.get("locale", "<missing>")
    theme = request.cookies.get("theme", "<missing>")
    print(json.dumps({
        "scenario": scenario,
        "protocol": request.environ["SERVER_PROTOCOL"],
        "cookie_fields": request.environ["scenario.cookie_fields"],
        "trace_fields": request.environ["scenario.trace_fields"],
        "locale": locale,
        "theme": theme,
    }), flush=True)
    return f"{locale}/{theme}", 200, {"Content-Type": "text/plain"}


server = make_server("127.0.0.1", 0, app, request_handler=PreferenceRequestHandler)
Path(sys.argv[1]).write_text(str(server.server_port))
server.serve_forever()
