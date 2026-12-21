"""Public registration request contracts. Never echo credentials in validation errors."""

from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationInfo, field_validator
from pydantic_core import PydanticCustomError

from app.services.passwords import PredictablePassword, normalize, validate_new_password


class EmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    email: str = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        try:
            address = validate_email(value.strip(), check_deliverability=False)
        except EmailNotValidError:
            raise ValueError("Invalid email address") from None
        # Treat local parts as case-insensitive for account lookup. Preserve +tags and dots.
        if len(address.normalized.lower()) > 254:
            raise ValueError("Invalid email address")
        return address.normalized

    @property
    def identity(self) -> str:
        return self.email.lower()


class Register(EmailRequest):
    first_name: str
    last_name: str

    @field_validator("first_name", "last_name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        name = value.strip()
        if not 1 <= len(name) <= 80 or not name.isprintable():
            raise ValueError("Invalid name")
        return name


class RegistrationReference(EmailRequest):
    registration_id: UUID


class VerifyEmail(RegistrationReference):
    otp: SecretStr

    @field_validator("otp")
    @classmethod
    def validate_code(cls, value: SecretStr) -> SecretStr:
        code = value.get_secret_value()
        if len(code) != 6 or not code.isascii() or not code.isdigit():
            raise ValueError("Invalid code")
        return value


class CompleteRegistration(RegistrationReference):
    registration_token: SecretStr
    password: SecretStr
    confirm_password: SecretStr

    @field_validator("registration_token")
    @classmethod
    def validate_token(cls, value: SecretStr) -> SecretStr:
        token = value.get_secret_value()
        if len(token) != 43 or not token.isascii():
            raise ValueError("Invalid registration token")
        return value

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: SecretStr) -> SecretStr:
        try:
            return SecretStr(validate_new_password(value.get_secret_value()))
        except PredictablePassword:
            raise PydanticCustomError("predictable_password", "Choose a more unique passphrase") from None

    @field_validator("confirm_password")
    @classmethod
    def confirm(cls, value: SecretStr, info: ValidationInfo) -> SecretStr:
        password = info.data.get("password")
        if password and normalize(value.get_secret_value()) != password.get_secret_value():
            raise ValueError("Passwords must match")
        return value


class Result(BaseModel):
    message: str


class Accepted(Result):
    registration_id: UUID


class EmailVerified(Result):
    registration_token: str = Field(repr=False)
    expires_in: int
