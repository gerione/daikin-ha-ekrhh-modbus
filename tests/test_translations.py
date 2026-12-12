"""Tests keeping the translation files in sync with the register tables."""

import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.translation import async_get_translations

from custom_components.daikin_ha_ekrhh_modbus.config_flow import (
    CONNECTION_SCHEMA,
    DATA_SCHEMA,
    OPTIONS_SCHEMA,
)
from custom_components.daikin_ha_ekrhh_modbus.const import DOMAIN

from .conftest import AIR2AIR, ALTHERMA_3, ALTHERMA_4, make_entry, setup_entry

ROOT = Path(__file__).parent.parent
COMPONENT = ROOT / "custom_components" / "daikin_ha_ekrhh_modbus"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_english_translation_matches_strings() -> None:
    """translations/en.json is a copy of strings.json."""
    assert _load(COMPONENT / "translations" / "en.json") == _load(
        COMPONENT / "strings.json"
    )


@pytest.mark.parametrize("language", ["en", "de"])
@pytest.mark.parametrize(
    ("section", "step", "schema"),
    [
        ("config", "user", DATA_SCHEMA),
        ("config", "reconfigure", CONNECTION_SCHEMA),
        ("options", "init", OPTIONS_SCHEMA),
    ],
)
def test_form_descriptions(language, section, step, schema) -> None:
    """Every field shown in the UI has a label and help text in both languages."""
    strings = _load(COMPONENT / "translations" / f"{language}.json")
    form = strings[section]["step"][step]
    for key in ("data", "data_description"):
        assert set(form[key]) == set(schema.schema)
        assert all(text.strip() for text in form[key].values())


def test_german_translation_coverage() -> None:
    """Keep every German label in sync with the integration's translation keys."""
    def keys(node, path=""):
        if isinstance(node, dict):
            for key, child in node.items():
                yield from keys(child, f"{path}.{key}")
        else:
            assert isinstance(node, str) and node.strip(), path
            yield path

    german = _load(COMPONENT / "translations" / "de.json")
    assert set(keys(german)) == set(keys(_load(COMPONENT / "strings.json")))


async def test_german_translations_load(hass: HomeAssistant, unit) -> None:
    """Home Assistant resolves German setup and entity names."""
    await setup_entry(hass, make_entry(ALTHERMA_3))
    config = await async_get_translations(hass, "de", "config", {DOMAIN})
    entities = await async_get_translations(hass, "de", "entity", {DOMAIN})
    prefix = f"component.{DOMAIN}"
    assert config[f"{prefix}.config.step.user.data.altherma_version"] == "Wärmepumpenmodell"
    assert entities[f"{prefix}.entity.climate.main_zone.name"] == "Hauptzone"
    assert entities[f"{prefix}.entity.binary_sensor.altherma3_input_31.name"] == "Verdichter läuft"


def test_generated_names_are_current(tmp_path: Path) -> None:
    """Running tools/gen_translations.py would not change the entity names."""
    copy = tmp_path / "component"
    shutil.copytree(COMPONENT, copy)
    subprocess.run(
        [sys.executable, "-I", str(ROOT / "tools" / "gen_translations.py"), str(copy)],
        check=True,
        capture_output=True,
    )
    assert _load(copy / "strings.json") == _load(COMPONENT / "strings.json")


@pytest.mark.parametrize("version", [ALTHERMA_3, ALTHERMA_4, AIR2AIR])
async def test_every_entity_has_a_name(hass: HomeAssistant, unit, version) -> None:
    """Each entity's translation key has a name in the translations."""
    names = _load(COMPONENT / "strings.json")["entity"]
    entry = make_entry(version, additional_zone=True)
    await setup_entry(hass, entry)
    for entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        assert entity.translation_key in names[entity.domain], entity.entity_id
        assert hass.states.get(entity.entity_id).name.startswith("daikin ")
