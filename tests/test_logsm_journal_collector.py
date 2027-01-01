"""Tests for `Actor[#Ops]` structured cursor-addressed journald collector and LogSM asset bridge."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from actorii.harness import bootstrap_agent_harness
from actorii.harness.ansible_ops import AnsibleOpsBridge
from actorii.vm import ActorVM


def test_read_journal_batch_cursor_validation_parsing_and_secret_scrubbing(tmp_path: Path) -> None:
    ops = AnsibleOpsBridge(logsm_dir=tmp_path)

    # 1. Reject malformed / injection cursor strings
    bad = ops.readJournalBatch("valkyrie", "--output=cat; rm -rf /", 10, "", "5m", False)
    assert bad.at("ok") is False
    assert "Invalid journald cursor" in str(bad.at("error"))

    # 2. Reject invalid unit names in `units_csv`
    bad_u = ops.readJournalBatch("valkyrie", "", 10, "sshd.service,../evil", "5m", False)
    assert bad_u.at("ok") is False
    assert "Invalid unit name" in str(bad_u.at("error"))

    # 3. Verify JSON row parsing, byte-array MESSAGE decoding, `hasMore` pagination, and secret scrubbing
    cur1 = "s=5610403c6f634cdf83cd9779ac220697;i=101;b=c30c220ddb5b47d6bb856d4480371151;m=100;t=200;x=300"
    cur2 = "s=5610403c6f634cdf83cd9779ac220697;i=102;b=c30c220ddb5b47d6bb856d4480371151;m=101;t=201;x=301"
    cur3 = "s=5610403c6f634cdf83cd9779ac220697;i=103;b=c30c220ddb5b47d6bb856d4480371151;m=102;t=202;x=302"

    fake_rows: List[Dict[str, Any]] = [
        {
            "__CURSOR": cur1,
            "__REALTIME_TIMESTAMP": "1798416000500000",
            "_HOSTNAME": "valkyrie",
            "_SYSTEMD_UNIT": "sshd.service",
            "SYSLOG_IDENTIFIER": "sshd-session",
            "PRIORITY": "6",
            "_PID": "4120",
            "_UID": "0",
            "MESSAGE": "Failed password for invalid user admin from 203.0.113.42 port 55112 ssh2 token=supersecret123",
        },
        {
            "__CURSOR": cur2,
            "__REALTIME_TIMESTAMP": "1798416002000000",
            "_HOSTNAME": "valkyrie",
            "_SYSTEMD_USER_UNIT": "llama-primary.service",
            "SYSLOG_IDENTIFIER": "llama-server",
            "PRIORITY": "4",
            "_PID": "8891",
            "_UID": "1001",
            "MESSAGE": list(b"CUDA VRAM low: making room for prompt cache"),
        },
        {
            "__CURSOR": cur3,
            "__REALTIME_TIMESTAMP": "1798416003000000",
            "_HOSTNAME": "valkyrie",
            "_SYSTEMD_UNIT": "audit",
            "SYSLOG_IDENTIFIER": "audit",
            "_AUDIT_TYPE_NAME": "USER_AUTH",
            "MESSAGE": "extra row beyond max_entries",
        },
    ]

    def _fake_run(host: str, argv: List[str], timeout_s: float = 8.0) -> Dict[str, Any]:
        assert f"--after-cursor={cur1}" in argv
        assert "-u" in argv and "sshd.service" in argv and "llama-primary.service" in argv
        return {
            "ok": True,
            "host": host,
            "offline": False,
            "exitCode": 0,
            "stdout": "\n".join(json.dumps(r) for r in fake_rows),
            "stderr": "",
        }

    ops._run_host_argv = _fake_run  # type: ignore[method-assign]
    batch = ops.readJournalBatch(
        "valkyrie",
        cur1,
        2,
        "sshd.service, llama-primary.service",
        "15m",
        False,
    )
    assert batch.at("ok") is True
    assert batch.at("count") == 2
    assert batch.at("hasMore") is True
    assert batch.at("nextCursor") == cur2
    entries = batch.at("entries")
    assert len(entries) == 2
    e0 = entries[0]
    assert e0.at("ts_us") == 1798416000500000
    assert e0.at("ts_sec") == 1798416000
    assert e0.at("unit") == "sshd.service"
    assert e0.at("ident") == "sshd-session"
    assert "supersecret123" not in e0.at("message")
    assert "[REDACTED]" in e0.at("message")
    e1 = entries[1]
    assert e1.at("unit") == "llama-primary.service"
    assert e1.at("message") == "CUDA VRAM low: making room for prompt cache"


def test_logsm_asset_listing_path_confinement_and_actor5_eval(tmp_path: Path, monkeypatch: Any) -> None:
    specs_dir = tmp_path / "specs"
    specs_dir.mkdir(parents=True)
    spec_payload = {"name": "demo_spec", "version": 1, "init": "idle"}
    (specs_dir / "demo_spec.json").write_text(json.dumps(spec_payload), encoding="utf-8")
    (tmp_path / "secret.key").write_text("should_not_be_listed", encoding="utf-8")

    monkeypatch.setenv("ACTORII_LOGSM_DIR", str(tmp_path))
    vm, _, _ = bootstrap_agent_harness(ActorVM(), enable_memory_graph=False, enable_engrams=False)

    listing = vm.eval_chunk('listLogsmAssets(Actor[#Ops], "specs")!!')
    assert listing.at("ok") is True
    assert listing.at("count") == 1
    assert listing.at("assets")[0].at("path") == "specs/demo_spec.json"

    loaded = vm.eval_chunk(
        """
        asset := readLogsmAsset(Actor[#Ops], "specs/demo_spec.json");
        parsed := parseJson(Actor[#Codecs], asset.at(#content));
        ^parsed.at(#name)!!
        """
    )
    assert loaded == "demo_spec"

    # Path traversal outside `logsm_dir` must be strictly rejected
    trav = vm.eval_chunk('readLogsmAsset(Actor[#Ops], "../etc/passwd")!!')
    assert trav.at("ok") is False
    bad_ext = vm.eval_chunk('readLogsmAsset(Actor[#Ops], "secret.key")!!')
    assert bad_ext.at("ok") is False


def test_fileout_and_dict_literal_roundtrip_with_dotted_integer_and_keyword_keys() -> None:
    """Regression test for live Bilby LogSMEngine `persistEngram` nested Dictionary literal round-trip."""
    from actorii.guardrails.fileout import ActorFileOutManager

    vm = ActorVM()
    vm.eval_chunk(
        """
        class LogSMRoundTrip [rules, instances] {
            Def initRT(self) {
                self.rules := #{
                    #'ssh.auth_fail': #{ select: 5, error: 9, "llama-primary.service": 7 },
                    0: #{ state: #idle, count: 1 }
                };
                self.instances := #{ "192.168.68.56|sshd.service": #{ fails: 3 } };
                ^self;
            }
        }
        Actor[#LogSMRoundTrip] := new(LogSMRoundTrip).initRT()!!
        """
    )
    exported = ActorFileOutManager().format_class_source(vm, "LogSMRoundTrip")
    vm2 = ActorVM()
    vm2.eval_chunk(exported)
    inst2 = vm2.global_vars["Actor"]["LogSMRoundTrip"]
    assert inst2._fields["rules"].at("ssh.auth_fail").at("select") == 5
    assert inst2._fields["rules"].at(0).at("state") == "idle"
    assert inst2._fields["instances"].at("192.168.68.56|sshd.service").at("fails") == 3

