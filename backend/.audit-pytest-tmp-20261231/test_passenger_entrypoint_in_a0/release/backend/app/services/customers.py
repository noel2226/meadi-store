"""Customer administration backed by the existing account identity."""

import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, or_, select

from app.core.auth import hash_password
from app.models.customer import Customer, CustomerAddress
from app.models.identity import AccessSession, Account, EmailVerification, PasswordReset
from app.schemas.customer import AddressRead, CustomerDetail, CustomerPage, CustomerRead


class DuplicateEmailError(Exception):
    pass


def _read(account: Account, customer: Customer) -> CustomerRead:
    return CustomerRead(id=account.id, first_name=customer.first_name, last_name=customer.last_name,
                        email=account.email, phone=customer.phone, status=customer.status,
                        email_verified=account.email_verified,
                        created_at=customer.created_at if customer.registration_date_known else None,
                        updated_at=customer.updated_at, last_login_at=customer.last_login_at)


def _locked(session: Session, customer_id: int):
    return session.exec(select(Account, Customer).join(Customer, Customer.account_id == Account.id)
                        .where(Account.id == customer_id, Account.role == "customer")
                        .with_for_update()).one_or_none()


def _commit(session: Session):
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
        if constraint == "uq_meadi_account_email" or "meadi_account.email" in str(error.orig):
            raise DuplicateEmailError() from error
        raise


def list_customers(session: Session, *, search: str | None, status: str | None,
                   page: int, per_page: int) -> CustomerPage:
    base = select(Account, Customer).join(Customer, Customer.account_id == Account.id).where(Account.role == "customer")
    if status:
        base = base.where(Customer.status == status)
    if search and search.strip():
        term = search.strip()
        full_name = func.coalesce(Customer.first_name, "") + " " + func.coalesce(Customer.last_name, "")
        base = base.where(or_(col(Account.email).icontains(term, autoescape=True),
                              col(Customer.first_name).icontains(term, autoescape=True),
                              col(Customer.last_name).icontains(term, autoescape=True),
                              full_name.icontains(term, autoescape=True),
                              col(Customer.phone).icontains(term, autoescape=True)))
    filtered = base.subquery()
    total = session.exec(select(func.count()).select_from(filtered)).one()
    rows = session.exec(base.order_by(col(Customer.created_at).desc(), col(Account.id).desc())
                        .offset((page - 1) * per_page).limit(per_page)).all()
    counts = dict(session.exec(select(Customer.status, func.count()).group_by(Customer.status)).all())
    recent = session.exec(select(func.count()).select_from(Customer).where(
        col(Customer.registration_date_known).is_(True),
        col(Customer.created_at) >= datetime.now(UTC) - timedelta(days=30))).one()
    return CustomerPage(items=[_read(account, customer) for account, customer in rows], total=total,
                        page=page, per_page=per_page,
                        overview={"total": sum(counts.values()), "active": counts.get("active", 0),
                                  "suspended": counts.get("suspended", 0), "recent": recent})


def get_customer(session: Session, customer_id: int) -> CustomerDetail | None:
    row = session.exec(select(Account, Customer).join(Customer, Customer.account_id == Account.id)
                       .where(Account.id == customer_id, Account.role == "customer")).one_or_none()
    if row is None:
        return None
    account, customer = row
    addresses = session.exec(select(CustomerAddress).where(CustomerAddress.customer_id == customer_id)
                             .order_by(col(CustomerAddress.id))).all()
    return CustomerDetail(**_read(account, customer).model_dump(),
                          addresses=[AddressRead.model_validate(a, from_attributes=True) for a in addresses])


def create_customer(session: Session, data) -> CustomerDetail:
    # A private unknown password keeps the account unusable until the owner
    # completes the existing email verification and password setup flow.
    account = Account(email=data.email, password_hash=hash_password(secrets.token_urlsafe(48)),
                      role="customer", email_verified=False, is_active=True)
    session.add(account)
    try:
        session.flush()
        session.add(Customer(account_id=account.id, first_name=data.first_name,
                             last_name=data.last_name, phone=data.phone))
        _commit(session)
    except IntegrityError as error:
        session.rollback()
        if session.exec(select(Account.id).where(Account.email == data.email)).first() is not None:
            raise DuplicateEmailError() from error
        raise
    return get_customer(session, account.id)


def update_customer(session: Session, customer_id: int, changes: dict) -> CustomerDetail | None:
    row = _locked(session, customer_id)
    if row is None:
        return None
    account, customer = row
    email = changes.pop("email", None)
    if email is not None and email != account.email:
        other_id = session.exec(select(Account.id).where(Account.email == email)).first()
        if other_id is not None and other_id != customer_id:
            session.rollback()
            raise DuplicateEmailError()
        session.execute(delete(AccessSession).where(AccessSession.account_id == customer_id))
        session.execute(delete(EmailVerification).where(EmailVerification.account_id == customer_id))
        session.execute(delete(PasswordReset).where(PasswordReset.account_id == customer_id))
        account.email = email
        account.email_verified = False
    customer.sqlmodel_update(changes)
    customer.updated_at = datetime.now(UTC)
    _commit(session)
    return get_customer(session, customer_id)


def set_status(session: Session, customer_id: int, status: str) -> CustomerDetail | None:
    row = _locked(session, customer_id)
    if row is None:
        return None
    account, customer = row
    customer.status = status
    customer.updated_at = datetime.now(UTC)
    account.is_active = status == "active"
    if status != "active":
        session.execute(delete(AccessSession).where(AccessSession.account_id == customer_id))
    _commit(session)
    return get_customer(session, customer_id)


def _clear_defaults(session: Session, customer_id: int, values: dict):
    for field in ("is_default_shipping", "is_default_billing"):
        if values.get(field):
            for address in session.exec(select(CustomerAddress).where(
                CustomerAddress.customer_id == customer_id, getattr(CustomerAddress, field).is_(True))).all():
                setattr(address, field, False)
    session.flush()  # Clear unique partial-index entries before assigning defaults.


def add_address(session: Session, customer_id: int, values: dict) -> CustomerAddress | None:
    row = _locked(session, customer_id)
    if row is None:
        return None
    _clear_defaults(session, customer_id, values)
    address = CustomerAddress(customer_id=customer_id, **values)
    session.add(address)
    row[1].updated_at = datetime.now(UTC)
    _commit(session)
    session.refresh(address)
    return address


def edit_address(session: Session, customer_id: int, address_id: int, values: dict) -> CustomerAddress | None:
    row = _locked(session, customer_id)
    if row is None:
        return None
    address = session.exec(select(CustomerAddress).where(CustomerAddress.id == address_id,
                                                          CustomerAddress.customer_id == customer_id)).one_or_none()
    if address is None:
        return None
    _clear_defaults(session, customer_id, values)
    address.sqlmodel_update(values)
    row[1].updated_at = datetime.now(UTC)
    _commit(session)
    session.refresh(address)
    return address


def delete_address(session: Session, customer_id: int, address_id: int) -> bool:
    row = _locked(session, customer_id)
    if row is None:
        return False
    address = session.exec(select(CustomerAddress).where(CustomerAddress.id == address_id,
                                                          CustomerAddress.customer_id == customer_id)).one_or_none()
    if address is None:
        return False
    session.delete(address)
    row[1].updated_at = datetime.now(UTC)
    _commit(session)
    return True
