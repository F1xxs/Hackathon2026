from pydantic import BaseModel, Field, SecretStr


class VisionSettings(BaseModel):
    vision_base_url: str = "https://api.openai.com/v1"
    vision_api_key: SecretStr = SecretStr("")
    vision_model: str = ""
    vision_timeout_seconds: float = Field(default=60, ge=1, le=180)
