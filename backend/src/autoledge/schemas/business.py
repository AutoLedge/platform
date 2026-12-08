import uuid
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from autoledge.models import MembershipRole

BusinessName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]

# An ISO 4217 code, taken exactly as sent: "usd" or " USD" is a 422, never
# trimmed or upper-cased. The screens offer a short list; the API accepts any
# three uppercase letters, like invoices.
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]


class BusinessCreate(BaseModel):
    """Body of POST /businesses. The creator becomes the owner: the owner is
    never taken from the body, so unknown fields (owner_id, role, id) are
    rejected with 422."""

    model_config = ConfigDict(extra="forbid")

    name: BusinessName
    currency: Currency = "CAD"


class BusinessUpdate(BaseModel):
    """Body of PATCH /businesses/{business_id}: change the name, the currency,
    or both. Only the fields sent change; at least one is required, and null
    is not a value. Same rules as creation. Unknown fields (role, id,
    owner_id) are rejected with 422."""

    model_config = ConfigDict(extra="forbid")

    name: BusinessName | None = None
    currency: Currency | None = None

    @model_validator(mode="after")
    def _at_least_one_field_and_no_nulls(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("send name, currency or both")
        nulls = [f for f in self.model_fields_set if getattr(self, f) is None]
        if nulls:
            raise ValueError(f"{', '.join(sorted(nulls))} can't be null")
        return self


class BusinessResponse(BaseModel):
    """A business the caller belongs to, and their role in it."""

    id: uuid.UUID
    name: str
    currency: str
    role: MembershipRole
