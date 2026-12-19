from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.api.schemas import CalculationResultOut
from app.calculations.resolvers import resolve_vendor
from app.calculations.schemas import InvalidParameterError, NoMatchingDataError
from app.calculations.vendors import get_vendor_outstanding

router = APIRouter(tags=["vendors"])


@router.get("/vendors/outstanding", response_model=CalculationResultOut)
def get_vendors_outstanding(
    vendor: Optional[str] = Query(None, description="Vendor name; omit for all vendors."),
    as_of: Optional[date] = Query(None, description="Reference date for overdue calculations."),
    overdue_only: bool = Query(False, description="Only include vendors that are overdue."),
    db: Session = Depends(get_db),
) -> CalculationResultOut:
    try:
        vendor_id = resolve_vendor(db, vendor)
        result = get_vendor_outstanding(db, vendor_id=vendor_id, as_of=as_of, overdue_only=overdue_only)
    except InvalidParameterError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except NoMatchingDataError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return CalculationResultOut(**result.to_dict())
