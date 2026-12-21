from uuid import UUID

from pydantic import BaseModel, ConfigDict, SecretStr, field_validator

from app.registration_schemas import EmailRequest
from app.services.passwords import MAX_LENGTH, normalize


class Credential(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    password: SecretStr

    @field_validator("password")
    @classmethod
    def validate_password(cls, value):
        # Keep login compatible with existing passwords. Creation policy is separate.
        password = normalize(value.get_secret_value())
        if not 1 <= len(password) <= MAX_LENGTH:
            raise ValueError("Invalid request")
        return SecretStr(password)


class Login(EmailRequest, Credential):
    pass


class Customer(BaseModel):
    id: UUID
    email: str
    first_name: str | None
    last_name: str | None
    email_verified: bool
