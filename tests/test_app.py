import os, tempfile
from datetime import date, timedelta
import pytest

ROOT = os.path.dirname(os.path.dirname(__file__))
import importlib.util
os.environ["DATABASE"] = os.path.join(tempfile.mkdtemp(), "test.db")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


monolith = load("monolith_app", "monolith/app.py")
expiry_app = load("expiry_app", "expiry_service/app.py")


def d(n): return (date.today() + timedelta(days=n)).isoformat()


@pytest.fixture
def client():
    monolith.app.config["TESTING"] = True
    return monolith.app.test_client()


def add(client, name="Paracetamol", price="5000", qty="10", exp=None):
    return client.post("/medicines/add", data={"name": name, "category_id": 1, "price": price,
                                               "quantity": qty, "expiry_date": exp or d(200)})


def test_crud_and_search(client):
    assert add(client).status_code == 302
    assert b"Paracetamol" in client.get("/").data
    assert b"Paracetamol" in client.get("/?q=para").data
    assert b"Paracetamol" not in client.get("/?q=zzz").data
    client.post("/medicines/1/edit", data={"name": "Analgin", "category_id": 2, "price": "3000",
                                           "quantity": "5", "expiry_date": d(100)})
    assert b"Analgin" in client.get("/").data
    client.post("/medicines/1/delete")
    assert b"Analgin" not in client.get("/").data


def test_validation(client):
    r = add(client, name="", price="abc")
    assert b"Dori nomi" in r.data and b"son bo" in r.data


def test_sale_reduces_stock_and_blocks_expired(client):
    add(client, "Aspirin", qty="10")
    add(client, "Eski", qty="10", exp=d(-5))
    client.post("/sales", data={"medicine_id": 2, "amount": 3})
    assert b"Aspirin" in client.get("/sales").data
    client.post("/sales", data={"medicine_id": 3, "amount": 1})
    page = client.get("/sales").data
    assert "Eski".encode() not in page.split(b"Sotuvlar tarixi")[1]


def test_alerts(client):
    add(client, "Kritik", exp=d(10))
    assert b"critical" in client.get("/alerts").data


def test_expiry_service():
    c = expiry_app.app.test_client()
    assert c.get(f"/api/expiry?date={d(-1)}").get_json()["status"] == "expired"
    assert c.get(f"/api/expiry?date={d(10)}").get_json()["status"] == "critical"
    assert c.get(f"/api/expiry?date={d(60)}").get_json()["status"] == "warning"
    assert c.get(f"/api/expiry?date={d(365)}").get_json()["status"] == "ok"
    assert c.get("/api/expiry?date=xx").status_code == 400
    r = c.post("/api/expiry/batch", json={"dates": [d(5), d(500)]})
    assert [x["status"] for x in r.get_json()] == ["critical", "ok"]
