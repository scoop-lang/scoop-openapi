"""Check the exported OpenAPI document against a live, locally bound service."""

import json
import subprocess
import sys
import time
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory

from jsonschema import Draft202012Validator
from openapi_spec_validator import validate


def export(exe, file):
    subprocess.run([exe, "--export-openapi", file], check=True, timeout=30)
    spec = json.loads(file.read_bytes())
    validate(spec)
    assert spec["openapi"] == "3.1.2"
    paths = spec["paths"]
    delete = paths["/users/{id}"]["delete"]
    assert delete["security"] == [{"bearerAuth": []}]
    assert "content" not in delete["responses"]["204"]
    page, keyword = paths["/users"]["get"]["parameters"]
    assert page["schema"]["default"] == 1 and not keyword["required"]
    schemas = spec["components"]["schemas"]
    assert schemas["UserOutput"]["required"] == ["id", "display_name"]
    assert "internalId" not in schemas["UserOutput"]["properties"]
    create = schemas["CreateUserInput"]
    assert create["required"] == ["display_name"]
    assert create["properties"]["age"]["default"] == 18
    assert create["properties"]["display_name"]["examples"] == ["Ada"]
    print("Validated the offline OpenAPI 3.1 document")
    return spec


def check_http(address, spec):
    count = 0

    def check(method, url, status, *, path=None, data=None, headers=None):
        nonlocal count
        count += 1
        headers = dict(headers or {})
        if isinstance(data, dict):
            data = json.dumps(data)
            headers["Content-Type"] = "application/json"
        connection = HTTPConnection(address, timeout=10)
        try:
            connection.request(method, url, body=data, headers=headers)
            response = connection.getresponse()
            raw = response.read()
            media = response.getheader("Content-Type", "").split(";")[0]
        finally:
            connection.close()
        assert response.status == status, (method, url, status, response.status, raw)
        if url == "/docs":
            assert media == "text/html" and b"/openapi.json" in raw
            return
        if url == "/openapi.json":
            assert media == "application/json" and json.loads(raw) == spec
            return
        operation = spec["paths"][path or url.split("?")[0]][method.lower()]
        description = operation["responses"][str(status)]
        if "content" in description:
            assert media == "application/json"
            schema = description["content"][media]["schema"]
            value = json.loads(raw)
            Draft202012Validator({**schema, "components": spec["components"]}).validate(
                value
            )
            return value
        if status in (204, 403):
            assert raw == b""

    check("GET", "/openapi.json", 200)
    check("GET", "/docs", 200)
    user = {"id": 1, "display_name": "Ada"}
    item = "/users/{id}"
    assert check("GET", "/users/1", 200, path=item) == user
    assert check("GET", "/users/999", 404, path=item) == {"message": "not found"}
    check("GET", "/users/2", 403, path=item)
    for value in ("0", "abc", "9223372036854775808"):
        check("GET", "/users/" + value, 400, path=item)
    assert check("GET", "/users", 200) == [user]
    assert check("GET", "/users?page=3&keyword=%E6%9D%8E", 200) == [
        {"id": 3, "display_name": "李"}
    ]
    for query in ("page=0", "page=51", "page=1&page=2", "page=hello", "page="):
        check("GET", "/users?" + query, 400)
    assert check("GET", "/users/search", 200) == user
    assert check("GET", "/users/search?page=7&keyword=T", 200) == {
        "id": 7,
        "display_name": "T",
    }
    check("GET", "/users/search?page=0", 400)
    assert check("GET", "/users/defaults", 200) == "user true 1 2"
    assert check("GET", "/users/defaults?from=6&active=false", 200) == "user false 6 7"
    assert check("GET", "/users/defaults?name=Lin&to=5", 200) == "Lin true 1 5"
    check("GET", "/users/defaults?active=1", 400)
    check("GET", "/users/info", 400)
    assert (
        check(
            "GET",
            "/users/info",
            200,
            headers={"X-Client": "test", "Cookie": "theme=dark"},
        )
        == "GET test dark"
    )
    assert (
        check("GET", "/users/info", 200, headers={"X-Client": "browser"})
        == "GET browser light"
    )
    body = {"display_name": "Lin"}
    assert check("POST", "/users", 201, data=body) == {"id": 18, **body}
    assert check("POST", "/users", 201, data={**body, "age": 20, "note": "ok"}) == {
        "id": 20,
        **body,
        "note": "ok",
    }
    for invalid in (
        {},
        {"display_name": None},
        {"display_name": "x"},
        {"display_name": "A4"},
        {**body, "age": 101},
        {**body, "age": "2"},
    ):
        check("POST", "/users", 400, data=invalid)
    check("POST", "/users", 400, data="{", headers={"Content-Type": "application/json"})
    check("POST", "/users", 415, data="{}", headers={"Content-Type": "text/plain"})
    check("DELETE", "/users/1", 204, path=item)
    print(f"Verified {count} live HTTP responses")


def run(exe, root):
    spec = export(exe, root / "openapi.json")
    ready = root / "address"
    with subprocess.Popen([exe, "--listen-file", ready]) as service:
        try:
            for _ in range(300):
                if service.poll() is not None:
                    raise RuntimeError(f"service exited with {service.returncode}")
                if ready.exists() and (address := ready.read_text().strip()):
                    check_http(address, spec)
                    return
                time.sleep(0.05)
            raise TimeoutError("service did not bind a loopback port")
        finally:
            service.terminate()
            service.wait(timeout=10)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        run(Path(sys.argv[1]).resolve(), Path(directory))
