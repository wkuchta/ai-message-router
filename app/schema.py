"""Public HTTP contract and the much narrower arguments the model can supply."""
import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

Department = Literal["human-resources", "help-desk", "it", "kadry", "other"]


class Ticket(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    email: str = Field(max_length=254, examples=["jan.nowak@example.com"],
                       json_schema_extra={"format": "email"})
    message: str = Field(min_length=1, max_length=1500, examples=["Nie działa mi komputer."])

    @field_validator("email")
    @classmethod
    def mailbox(cls, value: str) -> str:
        # Deliberately accept one ASCII dot-atom mailbox, no display names or quoted forms.
        local, _, domain = value.partition("@")
        labels = domain.split(".")
        if ("=?" in local or len(local) > 64 or len(labels) < 2 or labels[-1].isdigit()
                or not all(re.fullmatch(r"[a-zA-Z0-9!#$%&'*+/=?^_{}|~\x60-]+", part)
                           for part in local.split("."))
                or not all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
                           for label in labels)):
            raise ValueError("Podaj jeden adres e-mail bez nazwy nadawcy.")
        return value

    @field_validator("message")
    @classmethod
    def usable_text(cls, value: str) -> str:
        if not value.strip() or "\0" in value or len(value.encode("utf-8")) > 3000:
            raise ValueError("Podaj niepustą treść o rozmiarze do 3000 bajtów UTF-8.")
        return value


class SendEmailArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    department: Department


class Receipt(BaseModel):
    request_id: UUID
    status: Literal["sent"] = "sent"
    department: Department
    recipient: str
    model: str
    tool: Literal["send_email"] = "send_email"
    processing_time_ms: int
