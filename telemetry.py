from fastapi import APIRouter
from fastapi.responses import JSONResponse
import budget_db

router = APIRouter(prefix="/finops", tags=["FinOps Telemetry"])


@router.get("/report")
async def finops_report():
    """
    Real-time FinOps report: tokens saved, cost saved, agent budgets.
    Example:
        curl http://localhost:8088/finops/report
    """
    data = await budget_db.get_telemetry()
    return JSONResponse(content=data)
