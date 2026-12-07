from fastapi import APIRouter, Depends, HTTPException, Request
from app.database import get_db_pool
from app.auth.jwt_filter import get_current_user
from app.scheduler.log_service import LogService


router = APIRouter(prefix="/logs", tags=["Logs"])


@router.get("/success")
async def get_success_logs(
    page: int = 1,
    per_page: int = 20,
    type: str = None,
    pool=Depends(get_db_pool),
    current_user: dict = Depends(get_current_user),
):
    role = current_user.get("role")

    # 🔴 ONLY ADMIN
    # if role != "Finance":
    #     raise HTTPException(403, "Only Admin can view logs")

    async with pool.acquire() as conn:
        tenant_schema = current_user.get("company_schema")
        service = LogService(conn)

        return await service.get_success_logs(
            tenant_schema,
            page,
            per_page,
            type
        )


@router.get("/error")
async def get_error_logs(
    page: int = 1,
    per_page: int = 20,
    type: str = None,
    pool=Depends(get_db_pool),
    current_user: dict = Depends(get_current_user),
):
    role = current_user.get("role")

    
    # if role != "Finance":
    #     raise HTTPException(403, "Only Admin can view logs")

    async with pool.acquire() as conn:
        tenant_schema = current_user.get("company_schema")
        service = LogService(conn)

        return await service.get_error_logs(
            tenant_schema,
            page,
            per_page,
            type
        )

@router.get("/scheduler/jobs")
async def get_scheduler_jobs(
    request: Request,
    jobName: str = None,
    status: str = None,
    from_date: str = None,
    to_date: str = None,
    page: int = 1,
    limit: int = 10,
    pool=Depends(get_db_pool),
    current_user: dict = Depends(get_current_user),
):
    # if current_user.get("role") != "Admin":
    #     raise HTTPException(403, "Only Admin can view scheduler jobs")

    schema = current_user.get("company_schema")

    async with pool.acquire() as conn:
        service = LogService(conn)

        return await service.get_scheduler_jobs(
            schema,
            jobName,
            status,
            from_date,
            to_date,
            page,
            limit
        )

@router.get("/failed")
async def get_my_error_logs(
    page: int = 1,
    per_page: int = 20,
    type: str = None,
    pool=Depends(get_db_pool),
    current_user: dict = Depends(get_current_user),
):
    async with pool.acquire() as conn:
        service = LogService(conn)

        return await service.get_my_error_logs(
            schema=current_user["company_schema"],
            created_by=current_user["user_id"],
            limit=per_page,
            offset=(page - 1) * per_page,
            type=type
        )


@router.get("/my-success")
async def get_my_success_logs(
    page: int = 1,
    per_page: int = 20,
    type: str = None,
    pool=Depends(get_db_pool),
    current_user: dict = Depends(get_current_user),
):
    async with pool.acquire() as conn:
        service = LogService(conn)

        return await service.get_my_success_logs(
            schema=current_user["company_schema"],
            created_by=current_user["user_id"],
            limit=per_page,
            offset=(page - 1) * per_page,
            type=type
        )
                