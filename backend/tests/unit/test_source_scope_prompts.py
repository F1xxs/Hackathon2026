import pytest

from backend.prompts import INSTRUCTIONS
from backend.prompts.project import project_instructions
from backend.prompts.tutoring import SOURCE_SCOPE, tutor_instructions


@pytest.mark.parametrize("persona", ["encouraging", "sarcastic"])
def test_selected_source_rules_apply_to_every_conversational_model(persona):
    assert SOURCE_SCOPE in tutor_instructions(persona)
    assert SOURCE_SCOPE in project_instructions(persona)
    assert SOURCE_SCOPE in INSTRUCTIONS["question"]
