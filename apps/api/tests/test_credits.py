"""Crédits de calcul (F15) : réservation au lancement, débit réel à la fin, solde jamais dépassé."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from industria_api import worker
from industria_api.config import get_settings
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import DBAPIError
from support import DbSettings, Register, crash_without_result
from test_simulation import run_to_completion, scenario, study


def credits(client: TestClient) -> dict[str, Any]:
    return dict(client.get("/api/credits").json())


def new_scenario(client: TestClient) -> str:
    return str(scenario(client, study(client)["latest_version"]["id"])["id"])


def set_granted(engine: Engine, amount: float) -> None:
    with engine.begin() as conn:
        conn.execute(text("UPDATE organizations SET credits_granted = :a"), {"a": amount})


def test_run_reserves_its_limit_then_pays_what_it_used(register: Register) -> None:
    client = register("eng@a.example")
    before = credits(client)
    assert before["granted"] == before["balance"] == 5 and before["used"] == 0
    limit = before["reserve"]["fast"]
    assert limit == pytest.approx(get_settings().run_timeout_s / 3600)
    sid = new_scenario(client)
    queued = client.post(f"/api/scenarios/{sid}/runs").json()
    assert credits(client)["used"] == pytest.approx(limit, abs=1e-6)
    worker.process_one()
    run = client.get(f"/api/runs/{queued['id']}").json()
    assert run["status"] == "succeeded", run["error"]
    # Sous 2 ms de calcul (machine rapide), le coût s'arrondit à 0 : colonne à 6 décimales.
    assert run["cpu_seconds"] > 0 and run["credits"] <= limit
    assert run["credits"] == pytest.approx(run["cpu_seconds"] / 3600, abs=1e-6)
    assert credits(client)["balance"] == pytest.approx(5 - run["credits"])


def test_failure_is_free_and_timeout_costs_the_reservation(
    register: Register, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = register("eng@a.example")
    sid = new_scenario(client)
    with monkeypatch.context() as m:
        m.setattr(worker, "run_compute", crash_without_result)
        assert run_to_completion(client, sid)["credits"] == 0
    monkeypatch.setattr(get_settings(), "run_timeout_s", 0.036)
    run = run_to_completion(client, sid)
    assert run["status"] == "timeout" and run["credits"] == pytest.approx(1e-5)


def test_stale_run_gives_its_reservation_back(register: Register, admin_engine: Engine) -> None:
    client = register("eng@a.example")
    client.post(f"/api/scenarios/{new_scenario(client)}/runs")
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE simulation_runs SET status = 'running', "
                "started_at = now() - interval '1 day'"
            )
        )
    assert worker.reap_stale() == 1
    assert credits(client)["used"] == 0


def test_launch_is_refused_when_the_balance_does_not_cover_the_reservation(
    register: Register, admin_engine: Engine
) -> None:
    client = register("eng@a.example")
    sid = new_scenario(client)
    limit = credits(client)["reserve"]["fast"]
    set_granted(admin_engine, 1.5 * limit)
    assert client.post(f"/api/scenarios/{sid}/runs").status_code == 202
    refused = client.post(f"/api/scenarios/{sid}/runs")
    assert refused.status_code == 402 and "insuffisants" in refused.json()["detail"]
    assert len(client.get(f"/api/scenarios/{sid}/runs").json()) == 1


def test_only_the_owner_role_grants_credits(register: Register, admin_engine: Engine) -> None:
    client = register("eng@a.example")
    other = register("bob@b.example", "B")
    org = client.get("/api/me").json()["active_organization_id"]
    grant = text("SELECT grant_credits(:o, 100, 'essai')")
    app = create_engine(DbSettings().test_database_url)  # type: ignore[call-arg]
    for statement in (grant, text("UPDATE organizations SET credits_granted = 1000")):
        with app.begin() as conn:
            conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": org})
            with pytest.raises(DBAPIError, match="permission denied"):
                conn.execute(statement, {"o": org} if statement is grant else {})
    app.dispose()
    with admin_engine.begin() as conn:
        assert conn.scalar(grant, {"o": org}) == 105
    assert credits(client)["granted"] == 105 and credits(other)["granted"] == 5
    events = client.get("/api/organization/audit-events").json()
    assert any(e["action"] == "credits.granted" for e in events)
