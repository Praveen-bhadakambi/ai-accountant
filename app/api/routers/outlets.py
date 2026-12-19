from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.api.schemas import CalculationResultOut
from app.calculations.schemas import NoMatchingDataError
from app.calculations.sales import get_outlet_ranking

router = APIRouter(tags=["outlets"])


@router.get("/outlets/performance", response_model=CalculationResultOut)
def get_outlets_performance(
    year: int = Query(..., ge=2020, le=2035),
    month: int = Query(..., ge=1, le=12),
    db: Session = Depends(get_db),
) -> CalculationResultOut:
    try:
        result = get_outlet_ranking(db, year, month)
    except NoMatchingDataError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return CalculationResultOut(**result.to_dict())
