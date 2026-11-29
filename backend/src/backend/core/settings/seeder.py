from pydantic import BaseModel, SecretStr


class SeederSettings(BaseModel):
    seed_teacher_password: SecretStr = SecretStr("")
    seed_student_password: SecretStr = SecretStr("")
