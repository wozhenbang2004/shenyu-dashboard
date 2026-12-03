"""Exercise built Dashboard with an isolated ShenYu Admin and MySQL."""

from argparse import ArgumentParser
from contextlib import contextmanager
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
from threading import Thread
from time import monotonic, sleep
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright
import pymysql
import requests


ADMIN_URL = os.environ["ADMIN_URL"]
NAMESPACE = "649330b6-c2d7-4edc-be8e-8a54df9eb385"
LIST = "/registry/findPageByQuery"
DELETE = "/registry/batch"


def call(method, path, headers=None, **kwargs):
    response = requests.request(method, ADMIN_URL + path, headers=headers, timeout=8, **kwargs)
    assert response.status_code == 200, (method, path, response.status_code)
    result = response.json()
    # Admin controllers use both AdminResult and ShenyuAdminResult envelopes.
    assert str(result.get("code")) == "200", (method, path, result.get("code"), result.get("message"))
    return result.get("data")


def login(password):
    return call("GET", "/platform/login", params={"userName": os.environ["ADMIN_USER"], "password": password})


def session():
    deadline = monotonic() + 150
    initial_password = os.environ["ADMIN_PASSWORD"]
    while True:
        try:
            initial = login(initial_password)
            break
        except (requests.RequestException, AssertionError, ValueError):
            if monotonic() >= deadline:
                raise AssertionError("the isolated Admin did not accept login")
            sleep(0.5)

    # Rotate the disposable schema account through the normal self-service API.
    new_password = "Aa9!" + secrets.token_hex(7)
    call("PUT", "/dashboardUser/modify-password/" + initial["id"],
         {"X-Access-Token": initial["token"]}, json={
             "password": new_password,
             "oldPassword": initial_password,
         })
    user = login(new_password)
    token = {"X-Access-Token": user["token"]}
    call("GET", "/dashboardUser/check/password", token)
    return user, token


def database(sql, *params):
    with pymysql.connect(
        host=os.environ["MYSQL_HOST"], port=int(os.environ["MYSQL_PORT"]),
        user=os.environ["MYSQL_USER"], password=os.environ["MYSQL_PASSWORD"],
        database=os.environ["MYSQL_DATABASE"], cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=5,
    ) as connection, connection.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()


def read_back(headers, prefix):
    db = list(database(
        "SELECT id, registry_id AS registryId, address FROM registry_config WHERE registry_id LIKE %s ORDER BY registry_id",
        prefix + "%",
    ))
    result = call("GET", LIST, headers, params={"registryId": prefix, "currentPage": 1, "pageSize": 20})
    api = sorted(({k: entry[k] for k in ("id", "registryId", "address")} for entry in result["dataList"]),
                 key=lambda row: row["registryId"])
    assert db == api, (db, api)
    return {"mysql": db, "admin": api}


@contextmanager
def serve_dashboard(dist, requests_log):
    # Static assets come from the chosen build. Every API response comes
    # directly from the temporary Admin and keeps its status and body.
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=dist, **kwargs)

        def log_message(self, *args):
            pass

        def do_GET(self):
            route = urlsplit(self.path).path
            if route == "/" or route == "/favicon.ico" or route.startswith("/static/"):
                super().do_GET()
            else:
                self.forward()

        def do_DELETE(self):
            self.forward()

        def do_POST(self):
            self.forward()

        def do_PUT(self):
            self.forward()

        def forward(self):
            headers = {key: self.headers[key] for key in ("Content-Type", "X-Access-Token", "Accept") if key in self.headers}
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length else None
            response = requests.request(self.command, ADMIN_URL + self.path, headers=headers, data=body, timeout=12)
            route = urlsplit(self.path).path
            if route in (LIST, DELETE):
                result = response.json()
                event = {"method": self.command, "path": route, "status": response.status_code, "code": result.get("code")}
                if route == LIST:
                    event["query"] = urlsplit(self.path).query
                    event["ids"] = [row["id"] for row in (result.get("data") or {}).get("dataList", [])]
                else:
                    event["ids"] = json.loads(body)
                requests_log.append(event)
            self.send_response(response.status_code)
            self.send_header("Content-Type", response.headers.get("Content-Type", "application/json"))
            self.send_header("Content-Length", str(len(response.content)))
            self.end_headers()
            self.wfile.write(response.content)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def exercise(browser, dist, user, headers, variant, action, offset):
    prefix = f"audit-{variant}-{action}-"
    for index, suffix in enumerate(("alpha", "beta")):
        call("POST", "/registry/insertOrUpdate", headers, json={
            "registryId": prefix + suffix,
            "address": f"127.0.0.1:{31000 + offset * 2 + index}",
            "protocol": "zookeeper",
        })
    before = read_back(headers, prefix)
    alpha, beta = before["mysql"]

    observed = []
    with serve_dashboard(dist, observed) as origin, browser.new_context(locale="en-US") as context:
        session_items = json.dumps({
            "token": user["token"], "userName": user["userName"],
            "userId": user["id"], "currentNamespaceId": NAMESPACE,
        })
        context.add_init_script("for (const [k, v] of Object.entries(" + session_items + ")) sessionStorage.setItem(k, v);"
                                " localStorage.setItem('shenyu-dashboard.locale', 'en-US');")
        page = context.new_page()
        page.set_default_timeout(15000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(origin + "/#/config/registry")
        query = page.get_by_role("button", name="Query", exact=True)
        registry_filter = page.get_by_placeholder("RegistryId", exact=True)
        registry_filter.fill(prefix)
        query.click()
        alpha_row = page.get_by_role("row").filter(has_text=alpha["registryId"])
        beta_row = page.get_by_role("row").filter(has_text=beta["registryId"])

        def choose(row):
            row.locator(".semi-checkbox-inner-display").click()
            expect(row.get_by_role("checkbox")).to_be_checked()

        expect(alpha_row).to_be_visible()
        choose(alpha_row)
        if action == "query":
            registry_filter.fill(beta["registryId"])
            query.click()
        else:
            page.get_by_placeholder("Address", exact=True).fill(beta["address"])
            page.get_by_text("Items per page: 12", exact=True).click()
            page.get_by_role("option").filter(has_text="Items per page: 20").click()

        expect(alpha_row).to_have_count(0)
        expect(beta_row).to_be_visible()

        def delete_selected():
            page.get_by_role("button", name="Delete", exact=True).click()
            page.get_by_role("button", name="Sure", exact=True).click()

        def delete_and_wait():
            with page.expect_response(lambda r: r.request.method == "DELETE" and r.url.endswith(DELETE)) as result:
                delete_selected()
            assert result.value.status == 200
            assert result.value.json()["code"] == 200

        if action == "query":
            choose(beta_row)
            delete_and_wait()
            expect(beta_row).to_have_count(0)
            after_confirm = read_back(headers, prefix)
            assert after_confirm["mysql"] == ([] if variant == "baseline" else [alpha])
            expected_ids = [[alpha["id"], beta["id"]]] if variant == "baseline" else [[beta["id"]]]
            after_reselect = None
        else:
            if variant == "baseline":
                delete_and_wait()
                assert [event["ids"] for event in observed if event["path"] == DELETE] == [[alpha["id"]]]
            else:
                delete_selected()
                expect(page.get_by_text("Please select data", exact=True)).to_be_visible()
                assert not any(event["path"] == DELETE for event in observed)
            after_confirm = read_back(headers, prefix)
            assert after_confirm["mysql"] == ([beta] if variant == "baseline" else [alpha, beta])
            choose(beta_row)
            delete_and_wait()
            expect(beta_row).to_have_count(0)
            after_reselect = read_back(headers, prefix)
            assert after_reselect["mysql"] == ([] if variant == "baseline" else [alpha])
            expected_ids = [[alpha["id"]], [beta["id"]]] if variant == "baseline" else [[beta["id"]]]
        assert [event["ids"] for event in observed if event["path"] == DELETE] == expected_ids
        assert not errors, "an unexpected Dashboard error occurred"

    return {
        "variant": variant, "action": action, "before": before,
        "after_confirm": after_confirm, "after_reselect": after_reselect,
        "requests": observed,
    }


def main():
    options_parser = ArgumentParser()
    options_parser.add_argument("--baseline", type=Path, required=True)
    options_parser.add_argument("--candidate", type=Path, required=True)
    options = options_parser.parse_args()
    user, headers = session()
    result = {
        "mysql_version": database("SELECT VERSION() AS version")[0]["version"],
        "admin_commit": os.environ["ADMIN_SHA"],
        "chromium": None,
        "asset_manifests": {},
        "runs": [],
    }
    with sync_playwright() as playwright, playwright.chromium.launch() as browser:
        result["chromium"] = browser.version
        for offset, (variant, dist) in enumerate((("baseline", options.baseline), ("candidate", options.candidate))):
            result["asset_manifests"][variant] = hashlib.sha256((dist / ".vite/manifest.json").read_bytes()).hexdigest()
            for index, action in enumerate(("query", "size")):
                result["runs"].append(exercise(browser, dist, user, headers, variant, action, offset * 2 + index))
    output = Path("results/registry-admin-mysql.json")
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(f"{len(result['runs'])} Chromium comparisons checked against Admin and MySQL")


if __name__ == "__main__":
    main()
