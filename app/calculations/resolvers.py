"""
Resolves a human-typed outlet/vendor name to the real outlet_code/vendor_id
the calculation functions expect. Shared by app.llm.router (LLM-driven
questions) and app.api (direct HTTP query parameters) so this logic exists
in exactly one place.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.calculations.schemas import InvalidParameterError
from app.db.models import Outlet, Vendor


def resolve_outlet(session: Session, name: str | None, *, raise_type: type[Exception] = InvalidParameterError) -> str | None:
    if name is None:
        return None
    exact = session.scalar(select(Outlet).where(Outlet.outlet_name == name))
    if exact:
        return exact.outlet_code
    matches = list(session.scalars(select(Outlet).where(Outlet.outlet_name.ilike(f"%{name}%"))))
    if len(matches) == 1:
        return matches[0].outlet_code
    if not matches:
        all_names = [o.outlet_name for o in session.scalars(select(Outlet))]
        raise raise_type(f"Unknown outlet '{name}'. Known outlets: {', '.join(all_names)}.")
    raise raise_type(f"'{name}' matches more than one outlet: {', '.join(m.outlet_name for m in matches)}.")


def resolve_vendor(session: Session, name: str | None, *, raise_type: type[Exception] = InvalidParameterError) -> str | None:
    if name is None:
        return None
    exact = session.scalar(select(Vendor).where(Vendor.vendor_name == name))
    if exact:
        return exact.vendor_id
    matches = list(session.scalars(select(Vendor).where(Vendor.vendor_name.ilike(f"%{name}%"))))
    if len(matches) == 1:
        return matches[0].vendor_id
    if not matches:
        raise raise_type(f"Unknown vendor '{name}'.")
    names = ", ".join(m.vendor_name for m in matches[:5])
    raise raise_type(f"'{name}' matches more than one vendor: {names}.")
