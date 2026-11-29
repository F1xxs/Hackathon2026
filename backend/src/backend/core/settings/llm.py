from typing import Literal

from pydantic import BaseModel, Field, SecretStr


class LLMSettings(BaseModel):
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = ""
    llm_timeout_seconds: float = Field(default=45, ge=1, le=120)
    material_review_model: str = ""
    material_review_timeout_seconds: float = Field(default=30, ge=5, le=120)
    tutor_persona: Literal["encouraging", "sarcastic", "yoda"] = "encouraging"
