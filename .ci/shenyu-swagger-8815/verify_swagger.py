import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import time

import pymysql
import requests


admin_url = os.environ["ADMIN_URL"]
admin_user = os.environ["ADMIN_USER"]
fixture_url = os.environ["FIXTURE_URL"]
variant = sys.argv[1]


def admin(method, path, token=None, **kwargs):
    headers = {} if token is None else {"X-Access-Token": token}
    response = requests.request(method, admin_url + path, headers=headers, timeout=20, **kwargs)
    assert response.status_code == 200, (method, path, response.status_code)
    body = response.json()
    assert str(body.get("code")) == "200", (method, path, body.get("code"), body.get("message") if token else None)
    return body


def login(password):
    return admin("GET", "/platform/login", params={"userName": admin_user, "password": password})["data"]


def session():
    original = os.environ["ADMIN_PASSWORD"]
    deadline = time.monotonic() + 150
    while True:
        try:
            user = login(original)
            break
        except (AssertionError, KeyError, requests.RequestException):
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)
    replacement = "Aa9!" + secrets.token_hex(7)
    print("::add-mask::" + replacement, file=sys.stderr, flush=True)
    admin("PUT", "/dashboardUser/modify-password/" + user["id"], user["token"],
          json={"password": replacement, "oldPassword": original})
    return login(replacement)["token"]


def database(statement, params=()):
    with pymysql.connect(
        host=os.environ["MYSQL_HOST"], port=int(os.environ["MYSQL_PORT"]), user=os.environ["MYSQL_USER"],
        password=os.environ["MYSQL_PASSWORD"], database=os.environ["MYSQL_DATABASE"],
        cursorclass=pymysql.cursors.DictCursor, connect_timeout=5,
    ) as connection, connection.cursor() as cursor:
        cursor.execute(statement, params)
        return list(cursor.fetchall())


def read_document(context, path):
    rows = database(
        """SELECT a.id, a.context_path, a.api_path, a.http_method, t.tag_name
           FROM api a JOIN tag_relation r ON r.api_id=a.id
           JOIN tag t ON t.id=r.tag_id
           WHERE a.context_path=%s AND a.api_path=%s""",
        (context, path),
    )
    assert len(rows) == 1, {"expected": [context, path], "rows": rows}
    row = rows[0]
    assert row["tag_name"] == context and row["http_method"] == 0, row
    return row


def import_document(token, project, context, path):
    response = admin("POST", "/swagger/import", token, json={"projectName": project, "swaggerUrl": fixture_url})
    assert "Import successful" in response["message"], response["message"]
    row = read_document(context, path)
    detail = admin("GET", "/api/" + row["id"], token)["data"]
    assert (detail["contextPath"], detail["apiPath"]) == (context, path), detail
    return {"project_name": project, "http_import_code": response["code"], "context": context, "path": path,
            "mysql_group": row["tag_name"], "admin_readback": detail["apiPath"], "id": row["id"]}


def main():
    trusted_example = Path(__file__).with_name("fixture-swagger.json").read_bytes()
    public = requests.get(fixture_url, timeout=20)
    public.raise_for_status()
    assert not public.history and public.content == trusted_example
    token = session()
    assert not database("SELECT id FROM api")
    if variant == "baseline":
        expected = (("/nventory", "/nventory/items"), ("/inventory", "/inventory/items"), ("/atalog/", "/atalog/items"))
    else:
        expected = (("/inventory", "/inventory/items"), ("/inventory", "/inventory/items"), ("/catalog", "/catalog/items"))
    scenarios = [
        import_document(token, project, context, path)
        for project, (context, path) in zip(("inventory", "/inventory", "catalog/"), expected, strict=True)
    ]
    assert scenarios[0]["id"] != scenarios[1]["id"]
    receipt = {
        "variant": variant,
        "mysql_version": database("SELECT VERSION() AS version")[0]["version"],
        "fixture_url": fixture_url,
        "fixture_sha256": hashlib.sha256(trusted_example).hexdigest(),
        "scenarios": scenarios,
    }
    Path("results/observed.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
