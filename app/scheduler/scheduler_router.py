from fastapi import APIRouter, Depends, HTTPException
import asyncio

from app.database import get_db_pool
from app.auth.jwt_filter import get_current_user

from app.scheduler.scheduler import (
    trigger_single_tenant_sync,
    sync_sap_data,
    get_tenants,
    process_pending_upi_payments_by_tenant,
    trigger_bp_incremental_sync,
    trigger_item_incremental_sync,
    trigger_bp_full_sync,
    trigger_item_full_sync,
    trigger_branch_sync,
    trigger_bank_sync,
    trigger_gl_sync,
    trigger_warehouse_sync,
    trigger_bin_sync,
    trigger_merchant_sync,
    trigger_item_group_sync
)

router = APIRouter(
    prefix="/scheduler",
    tags=["Scheduler"]
)


# =====================================
# ALL MASTERS SYNC (FULL SYNC)
# =====================================
@router.post("/all-masters-sync")
@router.post("/all-masters-sync/{schema_id}")
@router.post("/master-sync")
@router.post("/master-sync/{schema_id}")
async def trigger_all_masters_sync(
    schema_id: str = None,
    db_pool=Depends(get_db_pool),
    current_user: dict = Depends(get_current_user)
):
    target_schema = schema_id
    if not target_schema:
        target_schema = current_user.get("company_schema")

    if not target_schema or target_schema == "ik_opspulse_b1":
        async with db_pool.acquire() as conn:
            tenants = await get_tenants(conn)
            if len(tenants) == 1:
                target_schema = tenants[0]["schema_id"]
            elif not target_schema:
                target_schema = "all"

    if target_schema == "all":
        asyncio.create_task(
            sync_sap_data(db_pool)
        )
        return {
            "status": "success",
            "schema_id": "all",
            "message": "Full sync started for ALL tenants in background. Master data including all items and all business partners are being synced."
        }

    asyncio.create_task(
        trigger_single_tenant_sync(
            db_pool,
            target_schema
        )
    )

    return {
        "status": "success",
        "schema_id": target_schema,
        "masters_synced": [
            "Branches",
            "Banks",
            "GL Accounts",
            "Warehouses",
            "Bins",
            "Merchant IDs",
            "Item Groups",
            "All Items",
            "All Business Partners"
        ],
        "message": f"All masters sync (including ALL items and ALL business partners) started for schema '{target_schema}'"
    }


# =====================================
# BUSINESS PARTNER FULL SYNC
# =====================================
@router.post("/bp-full-sync")
@router.post("/bp-full-sync/{schema_id}")
async def trigger_bp_full_sync_api(
    schema_id: str = None,
    db_pool=Depends(get_db_pool),
    current_user: dict = Depends(get_current_user)
):
    target_schema = schema_id or current_user.get("company_schema")
    if not target_schema or target_schema == "ik_opspulse_b1":
        async with db_pool.acquire() as conn:
            tenants = await get_tenants(conn)
            if tenants:
                target_schema = tenants[0]["schema_id"]

    if not target_schema:
        raise HTTPException(status_code=400, detail="Schema ID required")

    asyncio.create_task(
        trigger_bp_full_sync(
            db_pool,
            target_schema
        )
    )

    return {
        "status": "success",
        "schema_id": target_schema,
        "message": f"Business Partner FULL sync started for {target_schema}"
    }


# ===================================
# ITEM FULL SYNC
# ===================================
@router.post("/item-full-sync")
@router.post("/item-full-sync/{schema_id}")
async def trigger_item_full_sync_api(
    schema_id: str = None,
    db_pool=Depends(get_db_pool),
    current_user: dict = Depends(get_current_user)
):
    target_schema = schema_id or current_user.get("company_schema")
    if not target_schema or target_schema == "ik_opspulse_b1":
        async with db_pool.acquire() as conn:
            tenants = await get_tenants(conn)
            if tenants:
                target_schema = tenants[0]["schema_id"]

    if not target_schema:
        raise HTTPException(status_code=400, detail="Schema ID required")

    asyncio.create_task(
        trigger_item_full_sync(
            db_pool,
            target_schema
        )
    )

    return {
        "status": "success",
        "schema_id": target_schema,
        "message": f"Item FULL sync started for {target_schema}"
    }


# =====================================
# PAYMENT SYNC
# =====================================
@router.post("/payment-sync/{schema_id}")
async def trigger_payment_sync(
    schema_id: str,
    db_pool=Depends(get_db_pool),
    current_user: dict = Depends(get_current_user)
):

    asyncio.create_task(
        process_pending_upi_payments_by_tenant(
            db_pool,
            schema_id
        )
    )

    return {
        "status": "success",
        "schema_id": schema_id,
        "message": f"UPI payment posting started for {schema_id}"
    }

# =====================================
# BUSINESS PARTNER INCREMENTAL SYNC
# =====================================
@router.post("/bp-sync/{schema_id}")
async def trigger_bp_sync(
    schema_id: str,
    db_pool=Depends(get_db_pool),
    current_user: dict = Depends(get_current_user)
):

    asyncio.create_task(
        trigger_bp_incremental_sync(
            db_pool,
            schema_id
        )
    )

    return {
        "status": "success",
        "schema_id": schema_id,
        "message": f"Business Partner incremental sync started for {schema_id}"
    }

# ===================================
# ITEM INCREMENTAL SYNC
# ===================================
@router.post("/item-sync/{schema_id}")
async def trigger_item_sync(
    schema_id: str,
    db_pool=Depends(get_db_pool),
    current_user: dict = Depends(get_current_user)
):

    asyncio.create_task(
        trigger_item_incremental_sync(
            db_pool,
            schema_id
        )
    )

    return {
        "status": "success",
        "schema_id": schema_id,
        "message": f"Item incremental sync started for {schema_id}"
    }

@router.post("/branch-sync/{schema_id}")
async def branch_sync_api(
    schema_id: str,
    db_pool=Depends(get_db_pool),
    current_user=Depends(get_current_user)
):

    # -----------------------------------
    # SUPER ADMIN ONLY
    # -----------------------------------
    if current_user.get("role") != "Admin":
        raise HTTPException(
            status_code=403,
            detail="Only Admin can trigger Branch Sync."
        )

    asyncio.create_task(
        trigger_branch_sync(
            db_pool,
            schema_id
        )
    )

    return {
        "status": "success",
        "schema_id": schema_id,
        "message": f"Branch sync started for {schema_id}"
    }

@router.post("/bank-sync/{schema_id}")
async def bank_sync_api(
    schema_id: str,
    db_pool=Depends(get_db_pool),
    current_user=Depends(get_current_user)
):

    if current_user.get("role") != "Admin":
        raise HTTPException(
            status_code=403,
            detail="Only Admin can trigger Bank Sync."
        )

    asyncio.create_task(
        trigger_bank_sync(
            db_pool,
            schema_id
        )
    )

    return {
        "status": "success",
        "schema_id": schema_id,
        "message": f"Bank sync started for {schema_id}"
    }

# ===================================
# GL SYNC
# ===================================
@router.post("/gl-sync/{schema_id}")
async def gl_sync_api(
    schema_id: str,
    db_pool=Depends(get_db_pool),
    current_user=Depends(get_current_user)
):

    if current_user.get("role") != "Admin":
        raise HTTPException(
            status_code=403,
            detail="Only Admin can trigger GL Sync."
        )

    asyncio.create_task(
        trigger_gl_sync(
            db_pool,
            schema_id
        )
    )

    return {
        "status": "success",
        "schema_id": schema_id,
        "message": f"GL sync started for {schema_id}"
    }

# ===================================
# WAREHOUSE SYNC
# ===================================
@router.post("/warehouse-sync/{schema_id}")
async def warehouse_sync_api(
    schema_id: str,
    db_pool=Depends(get_db_pool),
    current_user=Depends(get_current_user)
):

    if current_user.get("role") != "Admin":
        raise HTTPException(
            status_code=403,
            detail="Only Admin can trigger Warehouse Sync."
        )

    asyncio.create_task(
        trigger_warehouse_sync(
            db_pool,
            schema_id
        )
    )

    return {
        "status": "success",
        "schema_id": schema_id,
        "message": f"Warehouse sync started for {schema_id}"
    }

# ===================================
# BIN SYNC
# ===================================
@router.post("/bin-sync/{schema_id}")
async def bin_sync_api(
    schema_id: str,
    db_pool=Depends(get_db_pool),
    current_user=Depends(get_current_user)
):

    if current_user.get("role") != "Admin":
        raise HTTPException(
            status_code=403,
            detail="Only Admin can trigger Bin Sync."
        )

    asyncio.create_task(
        trigger_bin_sync(
            db_pool,
            schema_id
        )
    )

    return {
        "status": "success",
        "schema_id": schema_id,
        "message": f"Bin sync started for {schema_id}"
    }

# ===================================
# MERCHANT MASTER SYNC
# ===================================
@router.post("/merchant-sync/{schema_id}")
async def merchant_sync_api(
    schema_id: str,
    db_pool=Depends(get_db_pool),
    current_user=Depends(get_current_user)
):

    if current_user.get("role") != "Admin":
        raise HTTPException(
            status_code=403,
            detail="Only Admin can trigger Merchant Master Sync."
        )

    asyncio.create_task(
        trigger_merchant_sync(
            db_pool,
            schema_id
        )
    )

    return {
        "status": "success",
        "schema_id": schema_id,
        "message": f"Merchant Master sync started for {schema_id}"
    }

# ===================================
# ITEM GROUP SYNC
# ===================================
@router.post("/item-group-sync/{schema_id}")
async def item_group_sync_api(
    schema_id: str,
    db_pool=Depends(get_db_pool),
    current_user=Depends(get_current_user)
):

    if current_user.get("role") != "Admin":
        raise HTTPException(
            status_code=403,
            detail="Only Admin can trigger Item Group Sync."
        )

    asyncio.create_task(
        trigger_item_group_sync(
            db_pool,
            schema_id
        )
    )

    return {
        "status": "success",
        "schema_id": schema_id,
        "message": f"Item Group sync started for {schema_id}"
    }