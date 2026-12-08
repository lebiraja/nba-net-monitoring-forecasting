"""Tests for live SNMP poller, xenoeye column alignment, and Grafana assets."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml

from netmon.live.poller import find_ifindex, rate_bps, snmp_value


def test_rate_bps_cases() -> None:
    assert rate_bps((10.0, 1000), (25.0, 1000 + 15 * 125_000)) == pytest.approx(1_000_000.0)
    # Counter reset / decrease returns None.
    assert rate_bps((10.0, 5000), (25.0, 4000)) is None
    # Zero or negative elapsed time returns None.
    assert rate_bps((10.0, 1000), (10.0, 2000)) is None
    assert rate_bps((15.0, 1000), (10.0, 2000)) is None


def test_snmp_value_and_find_ifindex_mocked(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "snmpget":
            return subprocess.CompletedProcess(cmd, 0, stdout="123456789\n", stderr="")
        if cmd[0] == "snmpwalk":
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=(
                    "IF-MIB::ifName.1 = STRING: lo\n"
                    "IF-MIB::ifName.2 = STRING: eth0\n"
                ),
                stderr="",
            )
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert snmp_value("vnode", "public", "1.3.6.1.2.1.31.1.1.1.10.2") == "123456789"
    assert find_ifindex("vnode", "public", "eth0") == 2

    with pytest.raises(LookupError):
        find_ifindex("vnode", "public", "eth9")


def test_mo_conf_fields_match_uplink_flows_schema() -> None:
    mo = json.loads(Path("live/xenoeye/mo/uplink/mo.conf").read_text(encoding="utf-8"))
    fields = mo["fwm"][0]["fields"]
    mo_cols = ["time"] + [f.replace(" desc", "").replace(" ", "_") for f in fields]

    schema_sql = Path("db/init/001_schema.sql").read_text(encoding="utf-8")
    match = re.search(r"CREATE TABLE uplink_flows\s*\((.*?)\);", schema_sql, re.S)
    assert match is not None
    cols = []
    for line in match.group(1).splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        col_name = stripped.split()[0]
        if col_name != "run_id":
            cols.append(col_name)

    assert mo_cols == cols


def test_grafana_config_and_dashboard_parse() -> None:
    ds_cfg = yaml.safe_load(
        Path("grafana/provisioning/datasources/netmon.yaml").read_text(encoding="utf-8")
    )
    assert ds_cfg["datasources"][0]["uid"] == "netmon"
    assert ds_cfg["datasources"][0]["jsonData"]["timescaledb"] is True

    dash_cfg = yaml.safe_load(
        Path("grafana/provisioning/dashboards/netmon.yaml").read_text(encoding="utf-8")
    )
    assert dash_cfg["providers"][0]["options"]["path"] == "/var/lib/grafana/dashboards"

    overview = json.loads(Path("grafana/dashboards/overview.json").read_text(encoding="utf-8"))
    assert len(overview["panels"]) == 3
    titles = {p["title"] for p in overview["panels"]}
    assert titles == {"Link Utilisation", "Alerts", "Top Talkers"}
