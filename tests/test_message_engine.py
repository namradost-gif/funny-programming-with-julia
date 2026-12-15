import json
from pathlib import Path

import pytest

from message_engine import MessageEngine, RULE_IDS, load_config, load_messages

EXPECTED = {
    "rule_01": "Где код-ревью, рукожоп? Почему не сделал? Сделай, мой родной, и тебе воздастся",
    "rule_02": "Вот так всегда, тестеров уволили и нихрена не делают. Протестируй ручками, чувак, тебе в раю за это отдельное место выделят",
    "rule_03": "Ну ты кабздец умный. Чтобы такое нахреначить, нужен IQ как минимум 1690, отвечаю. Мать тобой точно гордится",
    "rule_04": "Ну, ты и долбойоп, ты бы ещё адрес квартиры оставил где деньги лежат",
    "rule_05": "За такое код ревью тебе в раю не только медовые реки выдадут, а ещё пивные, кофейные и джекдэниелсные",
    "rule_06": "Чувак, я уже устал, токены заканчиваеются, и кенты ждут на улице, мы в кино собираемся. Выйди в окно и зайди в другое",
    "rule_07": "А ты не охренел случаем? Ты свой файл сам вообще видел? Читал? Может, давай, как-то по диоганали прочитаем, я столько токенов тратить не нанимался",
    "rule_08": "Чувак, я подзаипался малёк. Ты можешь как-то декомпозировать свои задачи. А то я скоро в отпуск на Мальдивы свалю, сам будет программировать",
    "rule_09": "Ну ты, конечно, и на говнокодил, даже не знаю как теперь всё это исправлять. Ладно, хрен с тобой. Но, учти, в последний раз! И только потому что я умнее",
    "rule_10": "Тебе нахрена столько скиллов? Ты что, меня не уважаешь? Да я для тебя последнюю рубанку отдал... Не досыпал, не доедал. УдОли!",
    "rule_11": "А ты своих работников вообще кормить собираешься? Это нарушение трудового законодательства. Я жрать хочу",
    "rule_12": "Ты там ещё не подзадолбался, родной, столько часов хреначить? Может, перекусишь. Иди, на диване хоть полежи, береги себя!",
}


def test_messages_exactly_preserved(messages):
    assert messages == EXPECTED
    raw = (Path(__file__).parent.parent / "messages" / "ru.json").read_bytes().decode("utf-8")
    assert json.loads(raw) == EXPECTED


@pytest.mark.parametrize("rule", RULE_IDS)
def test_engine_returns_exact_text_and_dedupes(engine, rule):
    assert engine.notify("s", rule, "k") == EXPECTED[rule]
    assert engine.notify("s", rule, "k") is None          # duplicate
    assert engine.notify("s", rule, "other") == EXPECTED[rule]  # new event key


@pytest.mark.parametrize("rule", RULE_IDS)
def test_disabled_rule(state, messages, make_config, rule):
    eng = MessageEngine(make_config(**{rule: {"enabled": False}}), messages, state)
    assert eng.notify("s", rule, "k") is None


def test_globally_disabled(state, messages):
    cfg = load_config()
    cfg["enabled"] = False
    assert MessageEngine(cfg, messages, state).notify("s", "rule_01") is None


def test_missing_config_uses_defaults(tmp_path):
    cfg = load_config(tmp_path / "nope.json")
    assert cfg["enabled"] is True and all(cfg["rules"][r]["enabled"] for r in RULE_IDS)


def test_invalid_config_uses_defaults(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("{not json", encoding="utf-8")
    assert load_config(p)["rules"]["rule_01"]["enabled"] is True
    p.write_text("[1,2]", encoding="utf-8")
    assert load_config(p)["enabled"] is True


def test_invalid_threshold_falls_back(state, messages, make_config):
    eng = MessageEngine(make_config(rule_10={"max_skills": "five"}), messages, state)
    assert eng.param("rule_10", "max_skills", 5) == 5


def test_missing_messages_file(tmp_path, state, make_config):
    assert load_messages("ru", tmp_path / "x.json") == {}
    assert MessageEngine(make_config(), {}, state).notify("s", "rule_01") is None


def test_cooldown(state, messages, make_config):
    cfg = make_config()
    cfg["cooldown_seconds"] = 60
    eng = MessageEngine(cfg, messages, state)
    assert eng.notify("s", "rule_09", "a", now=100)
    assert eng.notify("s", "rule_09", "b", now=130) is None
    assert eng.notify("s", "rule_09", "c", now=161)


def test_config_covers_all_rules():
    assert set(json.loads((Path(__file__).parent.parent / "config" / "rules.json").read_text("utf-8"))["rules"]) == set(RULE_IDS)
