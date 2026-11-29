from pydantic_settings import BaseSettings, SettingsConfigDict

from backend.core.settings.authentication import AuthenticationSettings
from backend.core.settings.knowledge import KnowledgeSettings
from backend.core.settings.llm import LLMSettings
from backend.core.settings.remote_connect import RemoteConnectSettings
from backend.core.settings.seeder import SeederSettings
from backend.core.settings.vision import VisionSettings
from backend.core.settings.watchdog import WatchdogSettings


class Settings(
    BaseSettings,
    AuthenticationSettings,
    KnowledgeSettings,
    LLMSettings,
    RemoteConnectSettings,
    SeederSettings,
    VisionSettings,
    WatchdogSettings,
):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
