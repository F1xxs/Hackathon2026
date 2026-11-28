from pydantic import BaseModel, Field, SecretStr, model_validator


class AuthenticationSettings(BaseModel):
    admin_api_key: SecretStr = SecretStr("")
    agent_api_key: SecretStr = SecretStr("")
    allowed_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
    ]
    session_cookie_secure: bool = False
    auth_rate_limit: int = Field(default=30, ge=1)
    create_test_teacher: bool = False
    test_teacher_email: str = "teacher@test.local"
    test_teacher_password: str = "TeacherPass123!"

    create_test_student: bool = False
    test_student_email: str = "student@test.local"
    test_student_password: str = "StudentPass123!"

    @model_validator(mode="after")
    def validate_service_keys(self) -> "AuthenticationSettings":
        admin, agent = self.admin_api_key.get_secret_value(), self.agent_api_key.get_secret_value()
        if any(key and len(key) < 32 for key in (admin, agent)):
            raise ValueError("API keys must contain at least 32 characters")
        if admin and admin == agent:
            raise ValueError("Admin and agent keys must be different")
        return self
