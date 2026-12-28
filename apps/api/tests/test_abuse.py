"""Revue de sécurité du 2026-12-28 : vol de compte à l'inscription, saturation, crédits."""

import copy
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from industria_api import security
from support import PASSWORD, FakeMailer, Register, new_client
from test_advanced import DECAY
from test_simulation import project

EMAIL = "ada@example.com"


def signup(email: str = EMAIL, password: str = PASSWORD) -> int:
    body = {"email": email, "password": password, "name": "Ada", "organization_name": "Acme"}
    return new_client().post("/api/auth/signup", json=body).status_code


def login(password: str) -> int:
    body = {"email": EMAIL, "password": password}
    return new_client().post("/api/auth/login", json=body).status_code


def test_signup_by_a_third_party_does_not_give_them_the_account(mailer: FakeMailer) -> None:
    attacker = "mot de passe du tiers"
    assert signup(password=attacker) == 202
    assert signup() == 202  # le vrai titulaire, ensuite
    client = new_client()
    token = mailer.token_for(EMAIL)
    r = client.post("/api/auth/verify-email", json={"token": token, "password": PASSWORD})
    assert r.status_code == 400 and "Mot de passe oublié" in r.json()["detail"]
    assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 422
    assert login(attacker) == 403  # toujours pas confirmé

    # La sortie proposée par le message : nouveau mot de passe, qui confirme aussi l'adresse.
    client.post("/api/auth/password-reset/request", json={"email": EMAIL})
    reset = {"token": mailer.token_for(EMAIL), "password": PASSWORD}
    assert client.post("/api/auth/password-reset/confirm", json=reset).status_code == 204
    assert (login(PASSWORD), login(attacker)) == (204, 401)


def test_wrong_password_keeps_the_confirmation_link(mailer: FakeMailer) -> None:
    signup()
    body = {"token": mailer.token_for(EMAIL), "password": "faute de frappe"}
    assert new_client().post("/api/auth/verify-email", json=body).status_code == 400
    body["password"] = PASSWORD
    assert new_client().post("/api/auth/verify-email", json=body).status_code == 204
    assert login(PASSWORD) == 204


def test_emails_are_limited_per_address(register: Register, mailer: FakeMailer) -> None:
    register(EMAIL)

    def ask(email: str) -> int:
        client = new_client()
        return client.post("/api/auth/password-reset/request", json={"email": email}).status_code

    before = len(mailer.sent)
    # Même réponse pour une adresse inconnue : la limite ne révèle pas les comptes.
    assert [ask(EMAIL) for _ in range(5)] == [202, 202, 202, 429, 429]
    assert [ask("inconnue@example.com") for _ in range(5)] == [202, 202, 202, 429, 429]
    assert len(mailer.sent) - before == 3
    assert [signup("eve@example.com") for _ in range(4)] == [202, 202, 202, 429]


def test_signups_are_limited_per_ip(mailer: FakeMailer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("industria_api.auth.client_ip", lambda _: "203.0.113.7")
    monkeypatch.setattr("industria_api.auth.hash_password", lambda _: "x")
    with ThreadPoolExecutor(8) as pool:  # simultanées : pas de dépassement
        codes = list(pool.map(lambda i: signup(f"u{i}@example.com"), range(24)))
    assert codes.count(202) == 20 and codes.count(429) == 4
    monkeypatch.setattr("industria_api.auth.client_ip", lambda _: "203.0.113.8")
    assert signup("autre@example.com") == 202


def test_passwords_are_hashed_one_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    running = peak = 0
    lock = threading.Lock()

    class SlowHasher:
        def hash(self, _: str) -> str:
            nonlocal running, peak
            with lock:
                running += 1
                peak = max(peak, running)
            time.sleep(0.05)
            with lock:
                running -= 1
            return "x"

    monkeypatch.setattr(security, "_hasher", SlowHasher())
    start = threading.Barrier(20)

    def attempt(_: int) -> int:
        start.wait()
        try:
            security.hash_password("x")
        except HTTPException as e:
            return e.status_code
        return 200

    with ThreadPoolExecutor(20) as pool:
        codes = list(pool.map(attempt, range(20)))
    assert peak == 1
    assert codes.count(200) == 8 and codes.count(503) == 12
    assert security.hash_password("x") == "x"  # la file se vide


def test_invitations_are_limited(register: Register, mailer: FakeMailer) -> None:
    ada, bob = register(EMAIL), register("bob@example.com")

    def invite(client: TestClient, email: str) -> int:
        body = {"email": email, "role": "viewer"}
        return client.post("/api/organization/invitations", json=body).status_code

    before = len(mailer.sent)
    # Un destinataire : 3 par jour, même en changeant de compte.
    assert [invite(ada, "cible@example.com") for _ in range(2)] == [201, 201]
    assert [invite(bob, "Cible@example.com") for _ in range(2)] == [201, 429]
    # Un expéditeur : 20 par jour, même en changeant d'organisation.
    assert ada.post("/api/organizations", json={"name": "Autre"}).status_code == 201
    assert [invite(ada, f"u{i}@example.com") for i in range(19)] == [201] * 18 + [429]
    assert len(mailer.sent) - before == 21
    assert invite(bob, "zoe@example.com") == 201


def test_free_credits_are_not_unlimited(register: Register) -> None:
    client = register(EMAIL)  # l'inscription crée déjà une organisation
    create = [client.post("/api/organizations", json={"name": f"O{i}"}) for i in range(3)]
    assert [r.status_code for r in create] == [201, 201, 409]
    # Quitter ou céder une organisation ne rend pas de droit : le compte se fait sur l'audit.
    other = register("bob@example.com")
    assert other.post("/api/organizations", json={"name": "B"}).status_code == 201


def test_oversized_bodies_are_refused() -> None:
    def chunks() -> Iterator[bytes]:  # sans Content-Length
        yield b'{"email": "'
        for _ in range(30):
            yield b"a" * 100_000

    client = new_client()
    r = client.post("/api/auth/login", content=chunks())
    assert r.status_code == 413 and r.json()["detail"] == "Requête trop volumineuse."
    assert client.post("/api/auth/login", content=b"a" * 2_100_000).status_code == 413


def test_api_documentation_is_not_public() -> None:
    client = new_client()
    paths = ("/docs", "/redoc", "/openapi.json")
    assert [client.get(p).status_code for p in paths] == [404, 404, 404]


def test_unit_that_never_finishes_is_refused(register: Register) -> None:
    client = register(EMAIL)
    spec = copy.deepcopy(DECAY)
    spec["model"]["temperature"]["unit"] = "9**9**9"
    r = client.post(
        f"/api/projects/{project(client)}/spec-studies", json={"name": "E", "spec": spec}
    )
    assert r.status_code == 422 and "unité inconnue" in r.text
