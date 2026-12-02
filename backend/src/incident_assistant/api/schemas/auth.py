"""Esquemas de autenticación (contracts/api-rest.md §2). Sin campos de autoría (FR-002)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from incident_assistant.api.schemas.common import ApiModel, UtcDatetime
from incident_assistant.auth.policy import PASSWORD_MAX_LENGTH
from incident_assistant.db.models.users import USERNAME_FORMAT


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=64, pattern=USERNAME_FORMAT)
    password: str = Field(min_length=1, max_length=PASSWORD_MAX_LENGTH)


class UserOut(ApiModel):
    id: int
    username: str
    display_name: str


class LoginResponse(ApiModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: UtcDatetime
    user: UserOut
