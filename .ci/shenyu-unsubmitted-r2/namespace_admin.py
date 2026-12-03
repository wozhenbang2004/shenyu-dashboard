"""Compare normal Python SDK service registration against one real Admin and MySQL."""

import json
import os
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import secrets
import subprocess
import sys
from threading import Thread
from time import monotonic, sleep
from urllib.parse import urlsplit

import pymysql
import requests


ADMIN_URL = os.environ["ADMIN_URL"]
ADMIN_USER = os.environ["ADMIN_USER"]
RESULTS = Path("results")


def call(method, path, headers=None, **kwargs):
    response = requests.request(method, ADMIN_URL + path, headers=headers, timeout=5, **kwargs)
    assert response.status_code == 200, (method, path, response.status_code)
    body = response.json()
    assert str(body.get("code")) == "200", (method, path, body.get("code"), body.get("message"))
    return body.get("data")


def login(password):
    return call("GET", "/platform/login", params={"userName": ADMIN_USER, "password": password})


def database(sql, *params):
    with pymysql.connect(
        host=os.environ["MYSQL_HOST"], port=int(os.environ["MYSQL_PORT"]), user=os.environ["MYSQL_USER"],
        password=os.environ["MYSQL_PASSWORD"], database=os.environ["MYSQL_DATABASE"],
        cursorclass=pymysql.cursors.DictCursor, connect_timeout=5,
    ) as connection, connection.cursor() as cursor:
        cursor.execute(sql, params)
        return list(cursor.fetchall())


def wait_for(check, seconds):
    deadline = monotonic() + seconds
    while True:
        try:
            return check()
        except (AssertionError, ValueError, requests.RequestException):
            if monotonic() >= deadline:
                raise
            sleep(0.5)


def provision_namespaces():
    old_password = os.environ["ADMIN_PASSWORD"]
    initial = wait_for(lambda: login(old_password), 150)
    password = "Aa9!" + secrets.token_hex(7)
    print(f"::add-mask::{password}", file=sys.stderr, flush=True)
    call("PUT", "/dashboardUser/modify-password/" + initial["id"], {"X-Access-Token": initial["token"]},
         json={"password": password, "oldPassword": old_password})
    headers = {"X-Access-Token": login(password)["token"]}
    plugins = database("SELECT id, name FROM plugin WHERE name IN ('contextPath','divide') ORDER BY name")
    assert [plugin["name"] for plugin in plugins] == ["contextPath", "divide"], plugins
    namespaces = {}
    for name in ("blue", "green"):
        namespace = call("POST", "/namespace/insertOrUpdate", headers,
                         json={"name": name, "description": f"{name} order service"})
        namespace_id = namespace["namespaceId"]
        for plugin in plugins:
            call("POST", f"/namespace-plugin/{namespace_id}/{plugin['id']}", headers)
        call("POST", "/namespace-plugin/enabledByNamespace", headers,
             json={"namespaceId": namespace_id, "enabled": True, "ids": [plugin["id"] for plugin in plugins]})
        namespaces[name] = namespace_id
    return namespaces, password


class OrdersService(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"orders service alive")


@contextmanager
def backend():
    with ThreadingHTTPServer(("127.0.0.1", 0), OrdersService) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


def configured_proxy(repo, context, port, namespace_ids):
    sys.path.insert(0, str(repo / "client"))
    from apache_shenyu_client.api import GatewayProxy
    from apache_shenyu_client.config import GatewayConfig

    url = urlsplit(ADMIN_URL)
    GatewayConfig.test = {"servers": url.hostname, "port": url.port}
    GatewayConfig.uri = {
        "app_name": "orders", "host": "127.0.0.1", "port": port, "context_path": context,
        "environment": "test", "rpc_type": "http",
    }
    GatewayConfig.register = {
        "servers": ADMIN_URL, "register_type": "http", "namespace_id": ";".join(namespace_ids),
        "props": {"username": ADMIN_USER, "password": os.environ["ADMIN_PASSWORD"]},
    }
    GatewayConfig.discovery_config = {
        "discovery_type": "local", "server_lists": "127.0.0.1:2181",
        "register_path": "/orders/discovery", "plugin_name": "divide", "props": {"service": "orders"},
    }
    return GatewayProxy()


def rules(context, namespace):
    return database(
        """SELECT r.id, r.rule_name, c.param_value AS path
           FROM rule r INNER JOIN selector s ON r.selector_id=s.id
           INNER JOIN plugin p ON p.id=s.plugin_id
           INNER JOIN rule_condition c ON c.rule_id=r.id
           WHERE p.name='divide' AND s.selector_name=%s AND s.namespace_id=%s
             AND r.namespace_id=s.namespace_id AND LOWER(c.param_type)='uri'""",
        context, namespace,
    )


def upstreams(context, namespace):
    return database(
        """SELECT u.upstream_url FROM selector s
           INNER JOIN plugin p ON p.id=s.plugin_id
           INNER JOIN discovery_rel r ON r.selector_id=s.id
           INNER JOIN discovery_upstream u ON u.discovery_handler_id=r.discovery_handler_id
           WHERE p.name='divide' AND s.selector_name=%s AND s.namespace_id=%s
             AND u.namespace_id=s.namespace_id""",
        context, namespace,
    )


def discovery(context, namespace):
    return database(
        """SELECT d.discovery_name, h.listener_node, h.props
           FROM selector s INNER JOIN plugin p ON p.id=s.plugin_id
           INNER JOIN discovery_rel r ON r.selector_id=s.id
           INNER JOIN discovery_handler h ON h.id=r.discovery_handler_id
           INNER JOIN discovery d ON d.id=h.discovery_id
           WHERE p.name='divide' AND s.selector_name=%s AND s.namespace_id=%s
             AND d.namespace_id=s.namespace_id""",
        context, namespace,
    )


def expect_discovery(context, namespace):
    rows = discovery(context, namespace)
    assert len(rows) == 1, rows
    row = rows[0]
    assert row["discovery_name"] == "defaultlocal" and row["listener_node"] == "/orders/discovery", row
    assert json.loads(row["props"]) == {"service": "orders"}, row
    return row


def expect_removed(context, namespace):
    remaining = upstreams(context, namespace)
    assert remaining == [], remaining


def expect_rule(context, namespace, path, rule_name):
    rows = rules(context, namespace)
    assert len(rows) == 1 and rows[0]["path"] == path and rows[0]["rule_name"] == rule_name, rows
    return rows[0]


def expect_upstream(context, namespace, port):
    rows = upstreams(context, namespace)
    assert rows == [{"upstream_url": f"127.0.0.1:{port}"}], rows
    return rows[0]["upstream_url"]


def register_service(repo, context, port, namespaces, expected):
    proxy = configured_proxy(repo, context, port, namespaces.values())
    path = context + "/list"
    name = "list-orders"
    assert proxy.register_metadata(path=path, rule_name=name)
    for key in expected:
        wait_for(lambda: expect_rule(context, namespaces[key], path, name), 20)
    assert proxy.register_uri()
    evidence = {}
    for key in expected:
        namespace = namespaces[key]
        address = wait_for(lambda: expect_upstream(context, namespace, port), 20)
        rule = expect_rule(context, namespace, path, name)
        response = call("GET", "/rule/" + rule["id"], {
            "X-Access-Token": proxy.register_token, "namespaceId": namespace,
        })
        api_paths = [item["paramValue"] for item in response["ruleConditions"] if item["paramType"].lower() == "uri"]
        assert response["name"] == name and api_paths == [path], (response["name"], api_paths)
        evidence[key] = {"admin_rule": name, "path": path, "mysql_upstream": address}
    return evidence


def run_variant(repo, variant, namespaces):
    with backend() as port:
        context = "/orders-" + variant
        expected = ("blue", "green") if variant == "candidate" else ("blue",)
        evidence = register_service(repo, context, port, namespaces, expected)
        green_control = None
        if variant == "baseline":
            green_control = register_service(repo, "/orders-green-control", port, {"green": namespaces["green"]}, ("green",))
            assert rules(context, namespaces["green"]) == []
            assert upstreams(context, namespaces["green"]) == []
            evidence["green"] = None
    payload = {"variant": variant, "namespaces": namespaces, "registered": evidence, "green_only": green_control,
               "mysql_version": database("SELECT VERSION() AS version")[0]["version"]}
    (RESULTS / f"admin-14-{variant}.json").write_text(json.dumps(payload, indent=2) + "\n")
    print(json.dumps(payload, sort_keys=True), flush=True)


def run_lifecycle(repo, variant, namespaces):
    context = "/orders-lifecycle-" + variant
    discovery_context = context + "-discovery"
    offline_context = context + "-offline"
    expected = ("blue", "green") if variant == "candidate" else ("blue",)
    with backend() as port:
        for key, namespace in namespaces.items():
            scoped = configured_proxy(repo, discovery_context, port, [namespace])
            path = discovery_context + "/list"
            assert scoped.register_metadata(path=path)
            wait_for(lambda: expect_rule(discovery_context, namespace, path, path), 20)
            register_service(repo, offline_context, port, {key: namespace}, (key,))

        proxy = configured_proxy(repo, discovery_context, port, namespaces.values())
        assert proxy.register_discovery_config()
        saved = {key: wait_for(lambda: expect_discovery(discovery_context, namespaces[key]), 20) for key in expected}
        proxy = configured_proxy(repo, offline_context, port, namespaces.values())
        assert proxy.offline_register()
        for key in expected:
            wait_for(lambda: expect_removed(offline_context, namespaces[key]), 20)

        if variant == "baseline":
            assert discovery(discovery_context, namespaces["green"]) == []
            saved["green"] = None
            expect_upstream(offline_context, namespaces["green"], port)
        remaining = {key: upstreams(offline_context, namespace) for key, namespace in namespaces.items()}

    payload = {"variant": variant, "discovery": saved, "remaining_after_offline": remaining,
               "basis": "candidate 06 endpoint correction applied in both arms"}
    (RESULTS / f"admin-14-lifecycle-{variant}.json").write_text(json.dumps(payload, indent=2) + "\n")
    print(json.dumps(payload, sort_keys=True), flush=True)


if __name__ == "__main__":
    command = sys.argv[1]
    if command in ("register", "lifecycle"):
        run = run_variant if command == "register" else run_lifecycle
        run(Path(sys.argv[2]).resolve(), sys.argv[3], json.loads(sys.argv[4]))
    else:
        namespaces, password = provision_namespaces()
        experiments = [("register", "baseline"), ("register", "candidate"),
                       ("lifecycle", "baseline"), ("lifecycle", "candidate")]
        assert len(sys.argv[1:]) == len(experiments)
        for (case, variant), repo in zip(experiments, sys.argv[1:]):
            subprocess.run(
                [sys.executable, __file__, case, repo, variant, json.dumps(namespaces)],
                env={**os.environ, "ADMIN_PASSWORD": password}, check=True,
            )
