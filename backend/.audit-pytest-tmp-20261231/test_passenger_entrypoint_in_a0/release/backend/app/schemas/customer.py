"""Public administrator contracts; credential hashes never enter responses."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, MISSING, StringConstraints

from app.core.auth import AccountEmail

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
def valid_phone(value: str) -> str:
    if sum(character.isdigit() for character in value) < 7:
        raise ValueError("Enter a phone number with at least seven digits.")
    return value


Phone = Annotated[str, StringConstraints(strip_whitespace=True, min_length=7, max_length=32,
                                         pattern=r"^[+0-9() .-]+$"), AfterValidator(valid_phone)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Status = Literal["active", "suspended", "deactivated"]


class CustomerQuery(BaseModel):
    search: Annotated[str | None, Field(max_length=254)] = None
    status: Status | None = None
    page: Annotated[int, Field(ge=1)] = 1
    per_page: Annotated[int, Field(ge=1, le=100)] = 20


class CustomerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first_name: Name
    last_name: Name
    email: AccountEmail
    phone: Phone | None = None


class CustomerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first_name: Name | MISSING = MISSING
    last_name: Name | MISSING = MISSING
    email: AccountEmail | MISSING = MISSING
    phone: Phone | None | MISSING = MISSING


class StatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Status


class AddressInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recipient_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    phone: Phone
    country: ShortText
    region: ShortText
    city: ShortText
    district: ShortText | None = None
    street_address: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    postal_code: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] | None = None
    address_type: Literal["home", "work", "other"] = "home"
    is_default_shipping: bool = False
    is_default_billing: bool = False


class AddressUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recipient_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | MISSING = MISSING
    phone: Phone | MISSING = MISSING
    country: ShortText | MISSING = MISSING
    region: ShortText | MISSING = MISSING
    city: ShortText | MISSING = MISSING
    district: ShortText | None | MISSING = MISSING
    street_address: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)] | MISSING = MISSING
    postal_code: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] | None | MISSING = MISSING
    address_type: Literal["home", "work", "other"] | MISSING = MISSING
    is_default_shipping: bool | MISSING = MISSING
    is_default_billing: bool | MISSING = MISSING


class AddressRead(AddressInput):
    id: int
    customer_id: int


class CustomerRead(BaseModel):
    id: int
    first_name: str | None
    last_name: str | None
    email: str | None
    phone: str | None
    status: Status
    email_verified: bool
    created_at: datetime | None
    updated_at: datetime
    last_login_at: datetime | None


class CustomerDetail(CustomerRead):
    addresses: list[AddressRead]


class CustomerPage(BaseModel):
    items: list[CustomerRead]
    total: int
    page: int
    per_page: int
    overview: dict[str, int]
