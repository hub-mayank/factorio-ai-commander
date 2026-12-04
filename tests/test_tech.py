"""Offline technology selection and research planning on small synthetic tech trees."""

import pytest

from server.rules.gamedata import Belt, GameData
from server.rules.tech import TIERS, ResearchPath, TechState


@pytest.fixture
def tiers():
    # The tier queries read only the entity registries, so no prototype dump is needed.
    return GameData.model_construct(
        sizes={name: (1, 1) for names in TIERS.values() for name in names},
        belts={name: Belt(items_per_s=15) for name in TIERS["belt"]},
        recipes={}, machines={}, inserters={}, fuel_values={}, electric_entities=[],
    )


def test_offline_state_skips_research(tiers):
    state = TechState.everything()
    assert state.recipe_enabled("unknown") and state.researched("unknown")
    assert state.path_for_recipes(["unknown"]).empty
    assert state.best("belt", tiers) == "express-transport-belt"
    assert state.upgrade_suggestions(tiers) == []


def test_export_normalizes_lua_tables_and_trigger_fields():
    state = TechState.from_export(
        {"mining": {"r": True, "p": {}, "u": ["drill"], "i": {}, "tr": "craft-item",
                    "ti": "plate", "tc": 3, "lv": 2},
         "automation": {"p": ["mining"], "i": [["red", 2]], "s": 4, "n": 5}},
        {"drill": {"e": True}, "machine": {"e": False}},
    )
    mining = state.techs["mining"]
    assert state.known == {"drill", "machine"} and state.enabled == {"drill"}
    assert state.researched("mining") and not state.researched("missing")
    assert mining.prereqs == [] and mining.unlocks == ["drill"] and mining.packs() == {}
    assert (mining.trigger, mining.trigger_item, mining.trigger_count, mining.level) == ("craft-item", "plate", 3, 2)
    assert state.techs["automation"].packs() == {"red": 10}


def test_unlocking_tech_prefers_shorter_remaining_path_then_name():
    state = TechState.from_export({
        "aaa-expensive": {"p": ["extra"], "u": ["gear"]}, "extra": {},
        "zeta": {"u": ["gear"]}, "alpha": {"p": ["done"], "u": ["gear"]}, "done": {"r": True},
    }, {})
    assert state.unlocking_tech("gear") == "alpha"
    assert state.unlocking_tech("unknown") is None


def test_research_paths_order_shared_prerequisites_and_count_only_queued_research():
    state = TechState.from_export({
        "target": {"u": ["machine", "gear"], "p": ["trigger", "setup", "basic", "done", "missing"],
                   "i": [["red", 2], ["green", 1]], "n": 3, "s": 5},
        "trigger": {"tr": "craft-item", "p": ["basic"], "n": 100, "s": 500, "i": [["red", 10]]},
        "setup": {}, "basic": {"n": 2, "s": 4, "i": [["red", 1]]}, "done": {"r": True},
    }, {"ready": {"e": True}})
    recipes = state.path_for_recipes(["ready", "unknown", "machine", "gear", "machine"])
    assert recipes.targets == ["gear", "machine", "ready", "unknown"]
    assert recipes.unknown == ["unknown"]
    tech = state.path_for_tech("target")
    assert tech.targets == ["target"] and not tech.unknown
    for path in (tech, recipes):
        assert path.techs == ["basic", "setup", "trigger", "target"]
        assert path.triggers == ["trigger"]
        assert path.packs == {"red": 8, "green": 3} and path.seconds == 23
        assert not path.empty
    assert state.path_for_tech("done").empty
    assert not ResearchPath(unknown=["unavailable"]).empty


def test_cyclic_prerequisites_are_visited_once():
    state = TechState.from_export({"one": {"p": ["two"]}, "two": {"p": ["one"]}}, {})
    assert state.path_for_tech("one").techs == ["two", "one"]


def test_belt_needs_its_underground_and_splitter_and_respects_floor(tiers):
    state = TechState()
    assert state.best("belt", tiers) == "transport-belt"
    state.enabled.update(["fast-transport-belt", "fast-underground-belt"])
    assert not state.entity_enabled("fast-transport-belt", tiers)
    state.enabled.add("fast-splitter")
    assert state.entity_enabled("fast-transport-belt", tiers)
    assert state.best("belt", tiers) == "fast-transport-belt"
    assert state.best("belt", tiers, floor="express-transport-belt") == "transport-belt"


@pytest.mark.parametrize("trigger_only", [False, True])
def test_upgrade_suggestions_report_shared_unlock_once_and_skip_unknown_tiers(tiers, trigger_only):
    state = TechState.from_export({
        "craft": {"tr": "craft-item"},
        "partial-belt-upgrade": {"u": ["fast-transport-belt"]},
        "shared": {"p": ["craft"], "u": ["assembling-machine-2", "steel-furnace"],
                   "tr": "craft-item" if trigger_only else None, "i": [["red", 2]], "n": 5},
    }, {})
    assert state.upgrade_suggestions(tiers) == [{
        "kind": "assembler", "now": "assembling-machine-1", "next": "assembling-machine-2",
        "tech": "shared", "first": None if trigger_only else "shared", "path": ["craft", "shared"],
        "triggers": ["craft", "shared"] if trigger_only else ["craft"], "packs": {} if trigger_only else {"red": 10},
    }]
