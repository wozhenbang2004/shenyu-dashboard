"""Compare SDK registration through a real Admin backed by MySQL."""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import pymysql
import requests


SOURCE = Path(__file__).resolve().parent
RESULTS = Path("results").resolve()
NAMESPACE = "649330b6-c2d7-4edc-be8e-8a54df9eb385"
REGISTER_PATHS = {
    "/shenyu-client/register-metadata",
    "/shenyu-client/register-uri",
    "/shenyu-client/register-discoveryConfig",
}


def save(name, value):
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / name).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def get_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(cwd, *args):
    return subprocess.check_output(["git", "-C", str(cwd), *args], text=True).strip()


def prepare_sdk(case, variant):
    spec = json.loads((SOURCE / "candidates.json").read_text())[case]
    directory = Path(os.environ["RUNNER_TEMP"]) / f"shenyu-sdk-{case}-{variant}"
    directory.mkdir()
    git(directory, "init", "--quiet")
    git(directory, "remote", "add", "origin", f"https://github.com/{spec['repository']}.git")
    git(directory, "fetch", "--quiet", "--no-tags", "--depth=1", "origin", spec["base"])
    git(directory, "checkout", "--quiet", "--detach", "FETCH_HEAD")
    require(git(directory, "rev-parse", "HEAD") == spec["base"], "wrong SDK checkout")
    base_tree = git(directory, "write-tree")
    if variant == "candidate":
        patch = SOURCE / "patches" / f"{case}.patch"
        require(get_sha(patch) == spec["patch_sha256"], "wrong candidate patch bytes")
        git(directory, "apply", "--index", "--check", str(patch))
        git(directory, "apply", "--index", str(patch))
    tree = git(directory, "write-tree")
    require(tree == (spec["tree"] if variant == "candidate" else base_tree), "wrong product tree")
    return directory, {"base": spec["base"], "tree": tree, "candidate": spec["head"]}


def db_connect():
    return pymysql.connect(
        host=os.environ["MYSQL_HOST"],
        port=int(os.environ["MYSQL_PORT"]),
        user=os.environ["MYSQL_USER"],
        password=os.environ["MYSQL_PASSWORD"],
        database=os.environ["MYSQL_DATABASE"],
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
        connect_timeout=5,
    )


def read_rows(sql, *params):
    with db_connect() as connection, connection.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()


def eventually(description, read, condition=bool, seconds=12):
    deadline = time.monotonic() + seconds
    while True:
        value = read()
        if condition(value):
            return value
        if time.monotonic() >= deadline:
            raise AssertionError(f"{description} did not reach the expected state")
        time.sleep(0.25)


def admin_token():
    response = requests.get(
        os.environ["ADMIN_URL"] + "/platform/login",
        params={"userName": os.environ["ADMIN_USER"], "password": os.environ["ADMIN_PASSWORD"]},
        timeout=4,
    )
    if response.status_code != 200:
        raise AssertionError(f"Admin login HTTP status {response.status_code}")
    data = response.json().get("data")
    token = data.get("token") if isinstance(data, dict) else None
    require(isinstance(token, str) and bool(token), "real Admin did not issue a login token")
    return token


def readiness():
    deadline = time.monotonic() + 150
    while True:
        try:
            admin_token()
            version = read_rows("SELECT VERSION() AS version")[0]["version"]
            require(read_rows("SELECT COUNT(*) AS count FROM selector"), "Admin schema unavailable")
            java_env = os.environ.copy()
            java_env.pop("JAVA_TOOL_OPTIONS", None)
            save("admin.json", {
                "admin_commit": os.environ["ADMIN_SHA"],
                "login": "HTTP login issued a token",
                "database": "MySQL",
                "database_version": version,
                "java": subprocess.run(
                    ["java", "-version"], env=java_env, capture_output=True, text=True, check=True,
                ).stderr,
            })
            print(f"Admin login and MySQL schema are ready (MySQL {version})")
            return
        except (AssertionError, requests.RequestException, pymysql.MySQLError, ValueError) as error:
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Admin startup timed out ({type(error).__name__})") from None
            time.sleep(2)


def selector_for(context):
    rows = read_rows(
        """SELECT s.id FROM selector s INNER JOIN plugin p ON p.id=s.plugin_id
           WHERE p.name='divide' AND s.selector_name=%s AND s.namespace_id=%s""",
        context, NAMESPACE,
    )
    return rows[0]["id"] if rows else None


def rules_for(context):
    return read_rows(
        """SELECT r.id, r.rule_name, c.param_value AS path
           FROM rule r INNER JOIN selector s ON r.selector_id=s.id
           INNER JOIN plugin p ON p.id=s.plugin_id
           INNER JOIN rule_condition c ON c.rule_id=r.id
           WHERE p.name='divide' AND s.selector_name=%s AND s.namespace_id=%s
             AND r.namespace_id=s.namespace_id AND LOWER(c.param_type)='uri'
           ORDER BY c.param_value, r.rule_name""",
        context, NAMESPACE,
    )


def stored_discovery(context):
    return read_rows(
        """SELECT d.discovery_name, d.discovery_type, d.plugin_name, d.server_list,
                  h.listener_node, h.handler, h.props
           FROM selector s INNER JOIN plugin p ON p.id=s.plugin_id
           INNER JOIN discovery_rel r ON r.selector_id=s.id
           INNER JOIN discovery_handler h ON h.id=r.discovery_handler_id
           INNER JOIN discovery d ON d.id=h.discovery_id
           WHERE p.name='divide' AND s.selector_name=%s AND s.namespace_id=%s
             AND d.namespace_id=s.namespace_id""",
        context, NAMESPACE,
    )


def upstreams(context):
    rows = read_rows(
        """SELECT u.upstream_url FROM selector s
           INNER JOIN plugin p ON p.id=s.plugin_id
           INNER JOIN discovery_rel r ON r.selector_id=s.id
           INNER JOIN discovery_upstream u ON u.discovery_handler_id=r.discovery_handler_id
           WHERE p.name='divide' AND s.selector_name=%s AND s.namespace_id=%s
             AND u.namespace_id=s.namespace_id
           ORDER BY u.upstream_url""",
        context, NAMESPACE,
    )
    return [row["upstream_url"] for row in rows]


class QuietHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # The legacy login URL carries credentials in its query string.
        pass

    def reply(self, status, body, content_type="text/plain"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class HealthyUpstream(QuietHandler):
    def do_GET(self):
        self.reply(200, b"ok")

    def do_HEAD(self):
        self.reply(200, b"")


@contextmanager
def serve(handler, port=0, host="127.0.0.1"):
    with ThreadingHTTPServer((host, port), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


def python_proxy(sdk, context, port):
    sys.path.insert(0, str(sdk / "client"))
    from apache_shenyu_client.api import GatewayProxy
    from apache_shenyu_client.config import GatewayConfig

    admin = urlsplit(os.environ["ADMIN_URL"])
    GatewayConfig.test = {"servers": admin.hostname, "port": admin.port}
    GatewayConfig.uri = {
        "app_name": "r4-python",
        "host": "127.0.0.1",
        "port": port,
        "context_path": context,
        "environment": "test",
        "rpc_type": "http",
    }
    GatewayConfig.register = {
        "servers": os.environ["ADMIN_URL"],
        "register_type": "http",
        "namespace_id": NAMESPACE,
        "props": {"username": os.environ["ADMIN_USER"], "password": os.environ["ADMIN_PASSWORD"]},
    }
    GatewayConfig.discovery_config = {
        "discovery_type": "local",
        "server_lists": "127.0.0.1:2181",
        "register_path": "/r4/registered-by-python",
        "plugin_name": "divide",
        "props": {"marker": "admin-persisted"},
    }
    return GatewayProxy()


def python_registration(sdk, context, candidate, evidence):
    with serve(HealthyUpstream) as first_port, serve(HealthyUpstream) as sentinel_port:
        discovery_context = context + "-config"
        discovery = python_proxy(sdk, discovery_context, first_port)
        require(discovery.register_metadata(path=discovery_context + "/health"), "fixture metadata rejected")
        eventually("fixture selector", lambda: selector_for(discovery_context))
        evidence["discovery_response_success"] = discovery.register_discovery_config()
        require(evidence["discovery_response_success"] is candidate, "discovery response did not distinguish versions")
        config_readback = lambda: stored_discovery(discovery_context)
        evidence["saved_discovery"] = eventually("saved discovery", config_readback) if candidate else config_readback()
        if candidate:
            require(len(evidence["saved_discovery"]) == 1, "unexpected number of stored discovery bindings")
            saved = evidence["saved_discovery"][0]
            require(
                saved["discovery_name"] == "defaultlocal"
                and saved["discovery_type"] == "local"
                and saved["plugin_name"] == "divide"
                and saved["server_list"] == "127.0.0.1:2181"
                and saved["listener_node"] == "/r4/registered-by-python"
                and json.loads(saved["handler"]) == {}
                and json.loads(saved["props"]) == {"marker": "admin-persisted"},
                "Admin did not save the discovery fields supplied by the SDK",
            )
        else:
            require(not evidence["saved_discovery"], "baseline unexpectedly stored discovery config")

        primary = python_proxy(sdk, context, first_port)
        sentinel = python_proxy(sdk, context, sentinel_port)
        require(primary.register_metadata(path=context + "/health"), "fixture metadata rejected")
        eventually("offline fixture selector", lambda: selector_for(context))
        require(primary.register_uri() and sentinel.register_uri(), "fixture instance registration rejected")
        primary_url = f"127.0.0.1:{first_port}"
        sentinel_url = f"127.0.0.1:{sentinel_port}"
        both = {primary_url, sentinel_url}
        evidence["upstreams_before_offline"] = eventually(
            "both live instances", lambda: upstreams(context), lambda rows: set(rows) == both,
        )
        evidence["offline_response_success"] = primary.offline_register()
        require(evidence["offline_response_success"] is candidate, "offline response did not distinguish versions")
        if candidate:
            evidence["upstreams_after_offline"] = eventually(
                "remove only the offlined instance", lambda: upstreams(context), lambda rows: rows == [sentinel_url],
            )
        else:
            evidence["upstreams_after_offline"] = upstreams(context)
            require(set(evidence["upstreams_after_offline"]) == both, "baseline upstream state changed unexpectedly")


def rust_register(sdk, case, variant, context, endpoints):
    lock = SOURCE / "Cargo.lock"
    shutil.copy2(lock, sdk / "Cargo.lock")
    examples = sdk / "shenyu-client-rust" / "examples"
    examples.mkdir(exist_ok=True)
    shutil.copy2(SOURCE / "register_axum.rs", examples / "r4_admin_probe.rs")
    target = Path(os.environ["RUNNER_TEMP"]) / f"shenyu-target-{case}-{variant}"
    config = {
        "shenyu": {
            "register": {
                "register_type": "http",
                "servers": ",".join(endpoints),
                "namespace_id": NAMESPACE,
                "props": {"username": os.environ["ADMIN_USER"], "password": os.environ["ADMIN_PASSWORD"]},
            },
            "uri": {
                "app_name": "r4-rust",
                "host": "127.0.0.1",
                "port": 18249,
                "context_path": context,
                "environment": "test",
                "rpc_type": "http",
            },
            "discovery": {
                "protocol": "http",
                "discovery_type": "local",
                "server_lists": "",
                "register_path": "/r4/rust",
                "plugin_name": "divide",
                "props": {},
            },
        },
    }
    with tempfile.TemporaryDirectory(prefix="shenyu-test-config-") as temporary:
        config_path = Path(temporary) / "config.yaml"
        config_path.write_text(json.dumps(config))
        config_path.chmod(0o600)
        command = [
            "cargo", "+" + os.environ["RUST_TOOLCHAIN"], "run", "--locked",
            "-p", "shenyu-client-rust", "--features", "axum", "--example", "r4_admin_probe",
        ]
        env = dict(os.environ, CARGO_TARGET_DIR=str(target), SHENYU_IT_CASE=case, SHENYU_IT_CONFIG=str(config_path))
        with (RESULTS / f"{case}-{variant}-cargo.log").open("w") as log:
            subprocess.run(command, cwd=sdk, env=env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=600)
    require(get_sha(sdk / "Cargo.lock") == get_sha(lock), "lockfile changed during Rust validation")


def read_admin_rule(rule_id):
    token = admin_token()
    response = requests.get(
        os.environ["ADMIN_URL"] + f"/rule/{rule_id}",
        headers={"X-Access-Token": token},
        timeout=5,
    )
    require(response.status_code == 200, f"Admin rule readback HTTP {response.status_code}")
    data = response.json().get("data")
    require(isinstance(data, dict), "Admin rule readback returned no rule")
    return {
        "name": data.get("name"),
        "paths": [condition["paramValue"] for condition in data["ruleConditions"] if condition["paramType"].lower() == "uri"],
    }


def rust_axum(sdk, context, variant, candidate, evidence):
    with serve(HealthyUpstream, 18249, "0.0.0.0"):
        rust_register(sdk, "09", variant, context, [os.environ["ADMIN_URL"]])
        rows = eventually("two SDK-generated rules", lambda: rules_for(context), lambda data: len(data) == 2)
        evidence["database_rules"] = rows
        evidence["admin_rule_readback"] = [read_admin_rule(row["id"]) for row in rows]
        expected = {context + "/", context + ("/api/health" if candidate else "/health")}
        require({(row["path"], row["rule_name"]) for row in rows} == {(path, path) for path in expected},
                "MySQL stored different URI conditions or rule names")
        require({(record["name"], tuple(record["paths"])) for record in evidence["admin_rule_readback"]}
                == {(path, (path,)) for path in expected}, "Admin REST rule readback did not match")


def rust_failover(sdk, context, variant, candidate, evidence):
    primary_requests = []
    backup_requests = []
    issued_token = None
    admin_url = os.environ["ADMIN_URL"]

    class UnavailablePrimary(QuietHandler):
        def unavailable(self):
            primary_requests.append({"method": self.command, "path": urlsplit(self.path).path})
            self.reply(503, b"primary unavailable")

        do_GET = unavailable
        do_POST = unavailable

    class RecordingRelay(QuietHandler):
        def do_GET(self):
            nonlocal issued_token
            route = urlsplit(self.path).path
            if route != "/platform/login":
                self.reply(404, b"unexpected route")
                return
            response = requests.get(admin_url + self.path, timeout=5, allow_redirects=False)
            data = response.json().get("data")
            issued_token = data.get("token") if isinstance(data, dict) else None
            backup_requests.append({"method": "GET", "path": route, "status": response.status_code,
                                    "admin_issued_token": bool(issued_token)})
            self.reply(response.status_code, response.content, response.headers.get("Content-Type", "application/octet-stream"))

        def do_POST(self):
            if self.path not in REGISTER_PATHS:
                self.reply(404, b"unexpected route")
                return
            token = self.headers.get("X-Access-Token")
            headers = {"Content-Type": self.headers["Content-Type"]}
            if token:
                headers["X-Access-Token"] = token
            response = requests.post(
                admin_url + self.path,
                data=self.rfile.read(int(self.headers["Content-Length"])),
                headers=headers,
                timeout=5,
                allow_redirects=False,
            )
            record = {
                "method": "POST", "path": self.path, "status": response.status_code,
                "admin_issued_token_present": bool(token and issued_token and token == issued_token),
                "admin_accepted_registration": response.content == b"success",
            }
            backup_requests.append(record)
            self.reply(response.status_code, response.content, response.headers.get("Content-Type", "application/octet-stream"))

    with serve(HealthyUpstream, 18249, "0.0.0.0"), serve(UnavailablePrimary) as primary, serve(RecordingRelay) as backup:
        evidence["primary_http"] = primary_requests
        evidence["real_backup_http"] = backup_requests
        rust_register(sdk, "10", variant, context, [f"http://127.0.0.1:{primary}", f"http://127.0.0.1:{backup}"])
        require(primary_requests and primary_requests[0] == {"method": "GET", "path": "/platform/login"},
                "SDK did not attempt the failed primary login")
        login_requests = [request for request in backup_requests if request["method"] == "GET"]
        posts = [request for request in backup_requests if request["method"] == "POST"]
        require({request["path"] for request in posts} == REGISTER_PATHS and len(posts) == 3,
                "expected metadata, URI, and discovery requests to reach real Admin")
        if candidate:
            require(len(login_requests) == 1 and login_requests[0]["status"] == 200 and login_requests[0]["admin_issued_token"],
                    "backup Admin did not issue a token")
            require(all(post["status"] == 200 and post["admin_issued_token_present"]
                        and post["admin_accepted_registration"] for post in posts),
                    "real backup Admin did not accept every request with its own token")
            evidence["saved_rule"] = eventually("backup Admin saved the rule", lambda: rules_for(context))
            require([(row["path"], row["rule_name"]) for row in evidence["saved_rule"]]
                    == [(context + "/health", context + "/health")], "real backup persisted a different rule")
        else:
            require(not login_requests, "baseline unexpectedly logged into the backup")
            require(all(post["status"] == 401 and not post["admin_issued_token_present"]
                        and not post["admin_accepted_registration"] for post in posts),
                    "baseline requests did not meet the missing-token 401 control")
            evidence["saved_rule"] = rules_for(context)
            require(not evidence["saved_rule"], "baseline unexpectedly persisted a rule")


def diagnostics():
    root = Path(os.environ["RUNNER_TEMP"])
    sources = [root / "shenyu-admin-r4-start.log", *(root / "shenyu-admin-r4/logs").glob("*.log")]
    key_re = re.compile(r"(-Dshenyu\.jwt\.secretKey=)[^\s]+")
    jwt_re = re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+\b")
    RESULTS.mkdir(parents=True, exist_ok=True)
    for index, source in enumerate(path for path in sources if path.is_file()):
        log = source.read_text(errors="replace")
        log = jwt_re.sub("[REDACTED_JWT]", key_re.sub(r"\1[REDACTED]", log))
        for env in ("ADMIN_PASSWORD", "MYSQL_PASSWORD"):
            log = log.replace(os.environ[env], "[REDACTED]")
        (RESULTS / f"admin-{index}-{source.name}").write_text(log)


def run(case, variant):
    evidence = {
        "case": case,
        "variant": variant,
        "admin_commit": os.environ["ADMIN_SHA"],
        "outcome": "failed",
    }
    try:
        sdk, evidence["sdk"] = prepare_sdk(case, variant)
        context = f"/r4-{case}-{variant}"
        evidence["selector_context"] = context
        require(selector_for(context) is None, "case must start with an empty selector")
        candidate = variant == "candidate"
        if case == "06":
            python_registration(sdk, context, candidate, evidence)
        elif case == "09":
            rust_axum(sdk, context, variant, candidate, evidence)
        elif case == "10":
            rust_failover(sdk, context, variant, candidate, evidence)
        else:
            raise ValueError("invalid case")
        require(git(sdk, "write-tree") == evidence["sdk"]["tree"], "product tree changed")
        git(sdk, "diff", "--exit-code")
        evidence["outcome"] = "candidate_behavior_verified" if candidate else "baseline_defect_observed"
        print(f"{case} {variant}: {evidence['outcome']}")
    except (AssertionError, subprocess.SubprocessError, requests.RequestException, pymysql.MySQLError) as error:
        evidence["failure"] = type(error).__name__
        if isinstance(error, AssertionError):
            evidence["failure_detail"] = str(error)
        print(f"{case} {variant}: {evidence.get('failure_detail', evidence['failure'])}", file=sys.stderr)
        raise SystemExit(1) from None
    finally:
        save(f"{case}-{variant}.json", evidence)


if __name__ == "__main__":
    if sys.argv[1:] == ["ready"]:
        readiness()
    elif sys.argv[1:] == ["diagnostics"]:
        diagnostics()
    else:
        require(sys.argv[2] in ("baseline", "candidate"), "invalid version")
        run(sys.argv[1], sys.argv[2])
