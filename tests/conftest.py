import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from message_engine import MessageEngine, load_config, load_messages  # noqa: E402
from state_manager import StateManager  # noqa: E402

T0 = 1_000_000.0
MIN, HOUR = 60.0, 3600.0


@pytest.fixture
def state(tmp_path):
    return StateManager(tmp_path / "state.db")


@pytest.fixture
def messages():
    return load_messages("ru")


@pytest.fixture
def make_config():
    def make(**rule_overrides):
        cfg = copy.deepcopy(load_config())
        for rule, params in rule_overrides.items():
            cfg["rules"][rule].update(params)
        return cfg
    return make


@pytest.fixture
def engine(state, messages, make_config):
    return MessageEngine(make_config(), messages, state)


def build_engine(state, messages, cfg):
    return MessageEngine(cfg, messages, state)
