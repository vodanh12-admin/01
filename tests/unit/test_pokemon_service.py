from modules.pokemon.service import PokemonService
from tests.fakes.fake_pokemon_api import FakeCard, FakePokemonAPI


def test_search_by_id():
    api = FakePokemonAPI([FakeCard(id="base1-4", name="Charizard")])
    service = PokemonService(api=api)
    result = service.search_sync("base1-4")
    assert result.ok is True
    assert result.card.name == "Charizard"
    assert "CHARIZARD" in result.info_text


def test_search_by_name():
    api = FakePokemonAPI([FakeCard(id="swsh1-1", name="Celebi")])
    service = PokemonService(api=api)
    result = service.search_sync("Celebi")
    assert result.ok is True
    assert result.card.id == "swsh1-1"


def test_search_invalid():
    api = FakePokemonAPI([])
    service = PokemonService(api=api)
    result = service.search_sync("NotARealCardXYZ")
    assert result.ok is False
    assert result.error


def test_search_empty_query():
    service = PokemonService(api=FakePokemonAPI())
    result = service.search_sync("  ")
    assert result.ok is False
