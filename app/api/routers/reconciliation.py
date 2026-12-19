from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Literal, Optional

from app.api.dependencies import get_db
from app.api.schemas import CalculationResultOut
from app.calculations.aggregator import get_aggregator_reconciliation, get_aggregator_reconciliation_by_outlet
from app.calculations.resolvers import resolve_outlet
from app.calculations.schemas import InvalidParameterError, NoMatchingDataError

router = APIRouter(tags=["reconciliation"])


@router.get("/reconciliation", response_model=CalculationResultOut)
def get_reconciliation(
    aggregator: Literal["Swiggy", "Zomato"] = Query(..., description="Which aggregator."),
    year: int = Query(..., ge=2020, le=2035),
    month: int = Query(..., ge=1, le=12),
    outlet: Optional[str] = Query(None, description="Outlet name; omit for all outlets combined."),
    by_outlet: bool = Query(False, description="If true, return a per-outlet breakdown instead."),
    db: Session = Depends(get_db),
) -> CalculationResultOut:
    try:
        if by_outlet:
            result = get_aggregator_reconciliation_by_outlet(db, aggregator, year, month)
        else:
            outlet_code = resolve_outlet(db, outlet)
            result = get_aggregator_reconciliation(db, aggregator, year, month, outlet_code=outlet_code)
    except InvalidParameterError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except NoMatchingDataError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return CalculationResultOut(**result.to_dict())
