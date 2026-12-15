import json

import security_monitor as sm
import event_handler as eh
from message_engine import load_config

AWS = "AK" + "IA" + "ABCDEFGHIJKLMNOP"
PW = 'db_password = "' + "hunter2hunter2" + '"'


def test_detects_kinds_without_values():
    kinds = sm.scan_text(f"key={AWS}\n{PW}\n-----BEGIN RSA PRIVATE KEY-----")
    assert {"AWS access key", "hardcoded secret", "private key"} <= set(kinds)
    assert AWS not in json.dumps(kinds)


def test_negative_and_placeholders():
    assert sm.scan_text("x = 1\npassword = os.environ['PW']") == []
    assert sm.scan_text('password = "changeme123"') == []
    assert sm.scan_text("") == [] and sm.scan_text(None) == []


def test_db_url():
    assert "database URL with password" in sm.scan_text("postgres://user:s3cretpw@host/db")


def test_warning_has_no_secret():
    w = sm.warning_text(sm.scan_text(AWS), "file")
    assert AWS not in w and "SECURITY WARNING" in w


def test_scan_file(tmp_path):
    f = tmp_path / "a.py"
    f.write_text(f"k='{AWS}'")
    assert sm.scan_file(f) == ["AWS access key"]
    assert sm.scan_file(tmp_path / "missing") == []


def payload(**kw):
    return {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": "x.py", "content": f"KEY='{AWS}'"}, **kw}


def test_handler_warns_plus_joke_and_never_leaks(state, messages):
    out = eh.run(payload(), state, load_config(), messages, 1.0)
    assert any("SECURITY WARNING" in m for m in out) and messages["rule_04"] in out
    assert AWS not in "\n".join(out)


def test_handler_joke_deduped_but_warning_remains(state, messages):
    eh.run(payload(), state, load_config(), messages, 1.0)
    out = eh.run(payload(), state, load_config(), messages, 2.0)
    assert any("SECURITY WARNING" in m for m in out) and messages["rule_04"] not in out


def test_warning_survives_disabled_rule_and_plugin(state, messages, make_config):
    cfg = make_config(rule_04={"enabled": False})
    out = eh.run(payload(), state, cfg, messages, 1.0)
    assert out and "SECURITY WARNING" in out[0] and messages["rule_04"] not in out
    cfg["enabled"] = False
    assert any("SECURITY WARNING" in m for m in eh.run(payload(), state, cfg, messages, 2.0))


def test_clean_write_is_silent(state, messages):
    p = payload()
    p["tool_input"]["content"] = "print('hi')"
    assert eh.run(p, state, load_config(), messages, 1.0) == []
