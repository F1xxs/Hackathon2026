from pydantic import BaseModel, SecretStr


class VisionSettings(BaseModel):
    vision_base_url: str = "https://api.openai.com/v1"
    vision_api_key: SecretStr = SecretStr("")
    vision_model: str = ""
