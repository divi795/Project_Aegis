from fastapi import APIRouter

from app.api.v1.endpoints import approvals, audit, auth, commands, devices, simulations

router = APIRouter(prefix="/api/v1")
router.include_router(auth.router)
router.include_router(commands.router)
router.include_router(approvals.router)
router.include_router(audit.router)
router.include_router(devices.router)
router.include_router(simulations.router)
