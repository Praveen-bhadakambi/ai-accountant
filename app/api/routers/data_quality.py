from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.api.schemas import CalculationResultOut
from app.calculations.data_quality import get_data_quality_summary

router = APIRouter(tags=["data-quality"])


@router.get("/data-quality", response_model=CalculationResultOut)
def get_data_quality(db: Session = Depends(get_db)) -> CalculationResultOut:
    result = get_data_quality_summary(db)
    return CalculationResultOut(**result.to_dict())
