import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.scheduler.log_service import LogService
from app.Integration.b1_master import SapMasterService
from app.Integration.b1_bp import SapBPService
from app.Integration.sap_api_client import SAPApiClient
from app.config.config_service import get_sap_config_by_schema
from app.Integration.payment_service import SapPaymentService
import json
from app.Integration.payment_service import (
    generate_error_id,
    extract_sap_error
)
from app.auth.jwt_service import JWTService

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()


# ===================================
# GET TENANTS
# ===================================
async def get_tenants(conn):

    query = """
        SELECT schema_id
        FROM ik_opspulse_b1.ik_config
    """

    return await conn.fetch(query)


# ===================================
# SYNC FOR ONE TENANT
# ===================================
async def sync_one_tenant(conn, schema_id):

    schema = schema_id

    log = LogService(conn)

    try:

        # 🔐 Login once per tenant
        config = await get_sap_config_by_schema(
            conn,
            schema_id
        )

        user_id = config["user_id"]

        await SAPApiClient.login(config)

        # ===================================
        # BRANCH
        # ===================================
        async def sync_branch():

            try:

                branches = await SAPApiClient.get_branches_all(
                    config
                )

                for b in branches:

                    print("BRANCH DATA =", b)

                    await SapMasterService.save_branch(
                        conn,
                        schema,
                        b,
                        schema_id,
                        user_id
                    )

                await log.log_success(
                    schema,
                    schema_id,
                    "Branch",
                    "Branch sync success",
                    user_id
                )

            except Exception as e:

                await log.log_error(
                    schema,
                    schema_id,
                    "Branch",
                    str(e),
                    user_id
                )


        # ===================================
        # BANK
        # ===================================
        async def sync_bank():

            try:

                banks = await SAPApiClient.get_banks_all(
                    config
                )

                for b in banks:

                    await SapMasterService.save_bank(
                        conn,
                        schema,
                        b,
                        schema_id,
                        user_id
                    )

                await log.log_success(
                    schema,
                    schema_id,
                    "Bank",
                    "Bank sync success",
                    user_id
                )

            except Exception as e:

                await log.log_error(
                    schema,
                    schema_id,
                    "Bank",
                    str(e),
                    user_id
                )


        # ===================================
        # GL
        # ===================================
        async def sync_gl():

            try:

                gl_accounts = await SAPApiClient.get_gl_master(
                    config
                )

                for g in gl_accounts:

                    await SapMasterService.save_gl_master(
                        conn,
                        schema,
                        g,
                        schema_id,
                        user_id
                    )

                await log.log_success(
                    schema,
                    schema_id,
                    "GLAccounts",
                    "GL sync success",
                    user_id
                )

            except Exception as e:

                await log.log_error(
                    schema,
                    schema_id,
                    "GLAccounts",
                    str(e),
                    user_id
                )


        # ===================================
        # ITEM GROUP
        # ===================================
        async def sync_item_group():

            try:

                item_groups = await SAPApiClient.get_item_groups_all(
                    config
                )

                for ig in item_groups:

                    await SapMasterService.save_item_group(
                        conn,
                        schema,
                        ig,
                        schema_id,
                        user_id
                    )

                await log.log_success(
                    schema,
                    schema_id,
                    "ItemGroup",
                    "Item Group sync success",
                    user_id
                )

            except Exception as e:

                await log.log_error(
                    schema,
                    schema_id,
                    "ItemGroup",
                    str(e),
                    user_id
                )


        # ===================================
        # ITEM
        # ===================================
        async def sync_item():

            try:

                async for page in SAPApiClient.get_items_all(
                    config
                ):

                    await SapMasterService.save_item(
                        conn,
                        schema,
                        page,
                        schema_id,
                        user_id
                    )

                await log.log_success(
                    schema,
                    schema_id,
                    "Item",
                    "Item sync success",
                    user_id

                )

            except Exception as e:

                await log.log_error(
                    schema,
                    schema_id,
                    "Item",
                    str(e),
                    user_id
                )


        # ===================================
        # BUSINESS PARTNER
        # ===================================
        async def sync_bp():

            try:

                async for bp_chunk in SAPApiClient.get_bp_all(
                    config
                ):

                    await SapBPService.save_bulk_bp(
                        conn,
                        schema,
                        bp_chunk,
                        user_id,
                        schema_id
                    )

                await log.log_success(
                    schema,
                    schema_id,
                    "BusinessPartner",
                    "BP sync success",
                    user_id
                )

            except Exception as e:

                await log.log_error(
                    schema,
                    schema_id,
                    "BusinessPartner",
                    str(e),
                    user_id
                )

        
        # ===================================
        # RUN PARALLEL
        # ===================================
        await sync_branch() 
        await sync_bank() 
        await sync_gl() 
        # ===================================
        # WAREHOUSE
        # ===================================
        try:

            warehouses = await SAPApiClient.get_warehouses_all(
                config
            )

            for w in warehouses:

                print(
                    "WAREHOUSE =",
                    w.get("WarehouseCode"),
                    "| BRANCH_ID =",
                    w.get("BusinessPlaceID")
                )

                await SapMasterService.save_warehouse(
                    conn,
                    schema,
                    w,
                    schema_id,
                    str(w.get("BusinessPlaceID")),
                    user_id
                )

            await log.log_success(
                schema,
                schema_id,
                "Warehouse",
                "Warehouse sync success",
                user_id
            )

        except Exception as e:

            await log.log_error(
                schema,
                schema_id,
                "Warehouse",
                str(e),
                user_id
            )
        # ===================================
        # BIN
        # ===================================
        try:

            bins = await SAPApiClient.get_bins_all(
                config
            )

            for b in bins:

                await SapMasterService.save_bin(
                    conn,
                    schema,
                    b,
                    schema_id,
                    user_id
                )

            await log.log_success(
                schema,
                schema_id,
                "Bin",
                "Bin sync success",
                user_id
            )

        except Exception as e:

            await log.log_error(
                schema,
                schema_id,
                "Bin",
                str(e),
                user_id
            )

        # ===================================
        # MERCHANT ID
        # ===================================
        try:

            merchant_ids = await SAPApiClient.get_merchant_ids_all(
                config
            )

            for m in merchant_ids:

                await SapMasterService.save_merchant_id(
                    conn,
                    schema,
                    m,
                    schema_id,
                    user_id
                )

            await log.log_success(
                schema,
                schema_id,
                "MerchantID",
                "Merchant ID sync success",
                user_id
            )

        except Exception as e:

            await log.log_error(
                schema,
                schema_id,
                "MerchantID",
                str(e),
                user_id
            )
        await sync_item_group()
        await sync_item() 
        await sync_bp()
     

    except Exception as e:

        import traceback

        traceback.print_exc()

        print("GLOBAL ERROR =", repr(e))

        await log.log_error(
            schema,
            schema_id,
            "GLOBAL_ERROR",
            str(e),
            user_id
        )

async def process_pending_upi_payments(db_pool):

    print("=" * 60)
    print("UPI TO SAP POSTING STARTED")
    print("=" * 60)

    async with db_pool.acquire() as conn:

        tenants = await get_tenants(conn)

    for tenant in tenants:

        schema_id = tenant["schema_id"]

        async with db_pool.acquire() as conn:

            rows = await conn.fetch(
                f"""
                SELECT DISTINCT h.payment_id
                FROM "{schema_id}".ik_inc_payment_header h
                INNER JOIN "{schema_id}".ik_inc_payment_paymeans_line p
                    ON h.payment_id = p.payment_id
                WHERE
                    h.status = 'Draft'
                    AND h.sap_status = 'Pending'
                    AND p.upi_status = 'SUCCESS'
                """
            )

            if not rows:
                continue

            print(
                f"FOUND {len(rows)} PAYMENTS FOR {schema_id}"
            )

            # Load config once per tenant
            config = await get_sap_config_by_schema(
                conn,
                schema_id
            )

            for row in rows:

                payment_id = row["payment_id"]

                payment_info = await conn.fetchrow(
                    f"""
                    SELECT created_by
                    FROM "{schema_id}".ik_inc_payment_header
                    WHERE payment_id = $1
                    """,
                    payment_id
                )

                created_by = payment_info["created_by"]

                

                try:

                    print(
                        f"PROCESSING PAYMENT : {payment_id}"
                    )

                    payload = await SapPaymentService.build_sap_payload_from_db(
                        conn,
                        schema_id,
                        payment_id
                    )

                    print("=" * 100)
                    print(
                        "SAP PAYLOAD =",
                        json.dumps(payload, indent=4, default=str)
                    )
                    print("=" * 100)

                    sap_response = await SAPApiClient.post_incoming_payment(
                        config,
                        payload
                    )

                    print(
                        "SAP RESPONSE =",
                        sap_response
                    )

                    await conn.execute(
                        f"""
                        UPDATE "{schema_id}".ik_inc_payment_header
                        SET
                            status='Close',
                            sap_status='Posted',
                            sap_docentry=$1,
                            sap_docnum=$2,
                            updated_at=NOW()
                        WHERE payment_id=$3
                        """,
                        str(sap_response.get("DocEntry")),
                        str(sap_response.get("DocNum")),
                        payment_id
                    )
                    print(
                        f"PAYMENT POSTED SUCCESSFULLY : {payment_id}"
                    )

                except Exception as e:

                    print(
                        f"PAYMENT FAILED : {payment_id}"
                    )

                    await log_payment_error(
                        conn,
                        schema_id,
                        payment_id,
                        payload if "payload" in locals() else {},
                        str(e),
                        created_by
                    )

                    continue



async def process_pending_upi_payments_by_tenant(
    db_pool,
    schema_id
):

    print("=" * 60)
    print(f"UPI TO SAP POSTING STARTED FOR {schema_id}")
    print("=" * 60)

    async with db_pool.acquire() as conn:

        rows = await conn.fetch(
            f"""
            SELECT DISTINCT h.payment_id
            FROM "{schema_id}".ik_inc_payment_header h
            INNER JOIN "{schema_id}".ik_inc_payment_paymeans_line p
                ON h.payment_id = p.payment_id
            WHERE
                h.status = 'Draft'
                AND h.sap_status = 'Pending'
                AND p.upi_status = 'SUCCESS'
            """
        )

        config = await get_sap_config_by_schema(
                    conn,
                    schema_id
                )

        for row in rows:

            payment_id = row["payment_id"]

            try:

                print("PROCESSING PAYMENT =", payment_id)

                payload = await SapPaymentService.build_sap_payload_from_db(
                    conn,
                    schema_id,
                    payment_id
                )

                

                sap_response = await SAPApiClient.post_incoming_payment(
                    config,
                    payload
                )

                await conn.execute(
                    f"""
                    UPDATE "{schema_id}".ik_inc_payment_header
                    SET
                        status='Close',
                        sap_status='Posted',
                        sap_docentry=$1,
                        sap_docnum=$2,
                        series_id=$3,
                        journal_remarks=$4,
                        updated_at=NOW()
                    WHERE payment_id=$5
                    """,
                    str(sap_response.get("DocEntry")),
                    str(sap_response.get("DocNum")),
                    sap_response.get("Series"),
                    sap_response.get("JournalRemarks"),
                    payment_id
                )

                print(
                    f"PAYMENT POSTED SUCCESSFULLY : {payment_id}"
                )

            except Exception as e:

                print(
                    f"PAYMENT FAILED : {payment_id}"
                )

                await log_payment_error(
                    conn,
                    schema_id,
                    payment_id,
                    payload if "payload" in locals() else {},
                    str(e),
                    created_by
                )
# ===================================
# DELETE EXPIRED JWT TOKENS
# ===================================
async def cleanup_expired_jwt_tokens(db_pool):

    print("=" * 60)
    print("JWT CLEANUP STARTED")
    print("=" * 60)

    try:

        jwt_service = JWTService(db_pool)

        deleted_count = await jwt_service.delete_expired_tokens(
            schema="ik_opspulse_b1"
        )

        print(
            f"JWT CLEANUP COMPLETED. DELETED TOKENS: {deleted_count}"
        )

    except Exception as e:

        logger.exception(
            f"JWT cleanup failed: {e}"
        )
async def log_payment_error(
    conn,
    tenant_schema,
    payment_id,
    payload,
    error,
    created_by
):

    error_id = await generate_error_id(
        conn,
        tenant_schema
    )

    await conn.execute(
        f"""
        INSERT INTO "{tenant_schema}".ik_error
        (
            error_id,
            schema_id,
            type,
            error_desc,
            json,
            created_by
        )
        VALUES
        (
            $1,$2,$3,$4,$5,$6
        )
        """,
        error_id,
        tenant_schema,
        "IncomingPaymentSAP",
        f"Payment ID {payment_id} : {extract_sap_error(error)}",
        json.dumps(payload, default=str),
        created_by
    )
    await conn.execute(
        f"""
        UPDATE "{tenant_schema}".ik_inc_payment_header
        SET
            sap_status='Failed',
            updated_at=NOW()
        WHERE payment_id=$1
        """,
        payment_id
    )


# ===================================
# MAIN SYNC (PARALLEL)
# ===================================
async def sync_sap_data(db_pool):

    print("=" * 60)
    print("SYNC STARTED")
    print("=" * 60)

    async with db_pool.acquire() as conn:

        tenants = await get_tenants(conn)

    async def run_for_tenant(schema_id):

        async with db_pool.acquire() as conn:

            await sync_one_tenant(
                conn,
                schema_id
            )

    await asyncio.gather(
        *[
            run_for_tenant(t["schema_id"])
            for t in tenants
        ]
    )


# ===================================
# TRIGGER FOR SINGLE TENANT (ONBOARD)
# ===================================
async def trigger_single_tenant_sync(
    db_pool,
    schema_id
):

    async with db_pool.acquire() as conn:

        await sync_one_tenant(
            conn,
            schema_id
        )

# ===================================
# BP INCREMENTAL SYNC
# ===================================
async def bp_incremental_sync(
    conn,
    schema_id
):

    schema = schema_id
    log = LogService(conn)
    print("=" * 60)
    print("BP INCREMENTAL SYNC STARTED")
    print("SCHEMA =", schema_id)
    print("=" * 60)

    try:

        # --------------------------
        # SAP LOGIN
        # --------------------------
        config = await get_sap_config_by_schema(
            conn,
            schema_id
        )

        user_id = config["user_id"]

        await SAPApiClient.login(config)

        # --------------------------
        # GET LAST SUCCESSFUL SYNC
        # --------------------------
        last_sync = await conn.fetchval(
            f"""
            SELECT executed_at
            FROM "{schema}".ik_success
            WHERE type = 'BusinessPartnerIncremental'
            ORDER BY executed_at DESC
            LIMIT 1
            """
        )

        if not last_sync:
            last_sync = await conn.fetchval(
                f"""
                SELECT executed_at
                FROM "{schema}".ik_success
                WHERE type = 'BusinessPartner'
                ORDER BY executed_at DESC
                LIMIT 1
                """
            )

        total = 0

        # --------------------------
        # INITIAL FULL LOAD
        # --------------------------
        if not last_sync:

            async for bp_chunk in SAPApiClient.get_bp_all(config):

                await SapBPService.save_bulk_bp(
                    conn,
                    schema,
                    bp_chunk,
                    user_id,
                    schema_id
                )

                total += len(bp_chunk)

            await log.log_success(
                schema=schema,
                schema_id=schema_id,
                type="BusinessPartnerIncremental",
                msg=f"{total} Business Partners synced (initial load)",
                created_by=user_id
            )

            return

        update_date = last_sync.strftime("%Y-%m-%d")
        update_time = last_sync.strftime("%H:%M:%S")

        logger.info(
            f"BP Incremental Sync From {update_date} {update_time}"
        )

        # --------------------------
        # FETCH FROM SAP
        # --------------------------
        async for bp_chunk in SAPApiClient.get_bp_incremental(
            config,
            update_date,
            update_time
        ):

            await SapBPService.save_bulk_bp(
                conn,
                schema,
                bp_chunk,
                user_id,
                schema_id
            )

            total += len(bp_chunk)

        # --------------------------
        # SUCCESS LOG
        # --------------------------
        await log.log_success(
            schema=schema,
            schema_id=schema_id,
            type="BusinessPartnerIncremental",
            msg=f"{total} Business Partners synced",
            created_by=user_id
        )

        logger.info(
            f"BP Incremental Sync Completed : {total}"
        )

    except Exception as e:

        logger.exception(
            "Business Partner Incremental Sync Failed"
        )

        await log.log_error(
            schema=schema,
            schema_id=schema_id,
            type="BusinessPartnerIncremental",
            msg=str(e),
            created_by=user_id if "user_id" in locals() else None
        )

        raise

# ===================================
# TRIGGER BP INCREMENTAL SYNC
# ===================================
async def trigger_bp_incremental_sync(
    db_pool,
    schema_id
):

    async with db_pool.acquire() as conn:

        await bp_incremental_sync(
            conn,
            schema_id
        )

# ===================================
# ITEM INCREMENTAL SYNC
# ===================================
async def item_incremental_sync(
    conn,
    schema_id
):

    schema = schema_id

    log = LogService(conn)

    try:

        # --------------------------
        # SAP LOGIN
        # --------------------------
        config = await get_sap_config_by_schema(
            conn,
            schema_id
        )

        user_id = config["user_id"]

        await SAPApiClient.login(config)

        # --------------------------
        # GET LAST SUCCESSFUL SYNC
        # --------------------------
        last_sync = await conn.fetchval(
            f"""
            SELECT MAX(executed_at)
            FROM "{schema}".ik_success
            WHERE type = 'ItemIncremental'
            """
        )

        if not last_sync:
            last_sync = await conn.fetchval(
                f"""
                SELECT executed_at
                FROM "{schema}".ik_success
                WHERE type = 'Item'
                ORDER BY executed_at DESC
                LIMIT 1
                """
            )

        total = 0

        if last_sync:

            update_date = last_sync.strftime("%Y-%m-%d")
            update_time = last_sync.strftime("%H:%M:%S")

        else:

            # --------------------------
            # INITIAL FULL LOAD
            # --------------------------
            async for item_chunk in SAPApiClient.get_items_all(config):

                await SapMasterService.save_item(
                    conn,
                    schema,
                    item_chunk,
                    schema_id,
                    user_id
                )

                total += len(item_chunk)

            await log.log_success(
                schema=schema,
                schema_id=schema_id,
                type="ItemIncremental",
                msg=f"{total} Items synced (initial load)",
                created_by=user_id
            )

            logger.info(
                f"Initial Item Sync Completed : {total}"
            )

            return

        logger.info(
            f"Item Incremental Sync From "
            f"{update_date} {update_time}"
        )

        # --------------------------
        # FETCH FROM SAP
        # --------------------------
        async for item_chunk in SAPApiClient.get_items_incremental(
            config,
            update_date,
            update_time
        ):

            await SapMasterService.save_item(
                conn,
                schema,
                item_chunk,
                schema_id,
                user_id
            )

            total += len(item_chunk)

        # --------------------------
        # SUCCESS LOG
        # --------------------------
        await log.log_success(
            schema=schema,
            schema_id=schema_id,
            type="ItemIncremental",
            msg=f"{total} Items synced",
            created_by=user_id
        )

        logger.info(
            f"Item Incremental Sync Completed : {total}"
        )

    except Exception as e:

        logger.exception(
            "Item Incremental Sync Failed"
        )

        await log.log_error(
            schema=schema,
            schema_id=schema_id,
            type="ItemIncremental",
            msg=str(e),
            created_by=user_id if "user_id" in locals() else None
        )

        raise
# ===================================
# TRIGGER ITEM INCREMENTAL SYNC
# ===================================
async def trigger_item_incremental_sync(
    db_pool,
    schema_id
):

    async with db_pool.acquire() as conn:

        await item_incremental_sync(
            conn,
            schema_id
        )

# ===================================
# INCREMENTAL + MASTER SYNC (30 MIN)
# ===================================
async def incremental_sync_data(db_pool):

    print("=" * 60)
    print("30 MIN MASTER SYNC STARTED")
    print("=" * 60)

    async with db_pool.acquire() as conn:

        tenants = await get_tenants(conn)

    async def run_for_tenant(schema_id):

        async with db_pool.acquire() as conn:

            schema = schema_id

            log = LogService(conn)

            try:

                config = await get_sap_config_by_schema(
                    conn,
                    schema_id
                )

                user_id = config["user_id"]

                await SAPApiClient.login(config)

                # # ===================================
                # # BRANCH (FULL)
                # # ===================================
                # try:

                #     branches = await SAPApiClient.get_branches_all(config)

                #     for b in branches:

                #         await SapMasterService.save_branch(
                #             conn,
                #             schema,
                #             b,
                #             schema_id,
                #             user_id
                #         )

                #     await log.log_success(
                #         schema,
                #         schema_id,
                #         "Branch",
                #         "30 min Branch sync success",
                #         user_id
                #     )

                # except Exception as e:

                #     await log.log_error(
                #         schema,
                #         schema_id,
                #         "Branch",
                #         str(e),
                #         user_id
                #     )

                # # ===================================
                # # BANK (FULL)
                # # ===================================
                # try:

                #     banks = await SAPApiClient.get_banks_all(config)

                #     for b in banks:

                #         await SapMasterService.save_bank(
                #             conn,
                #             schema,
                #             b,
                #             schema_id,
                #             user_id
                #         )

                #     await log.log_success(
                #         schema,
                #         schema_id,
                #         "Bank",
                #         "30 min Bank sync success",
                #         user_id
                #     )

                # except Exception as e:

                #     await log.log_error(
                #         schema,
                #         schema_id,
                #         "Bank",
                #         str(e),
                #         user_id
                #     )

                # # ===================================
                # # GL (FULL)
                # # ===================================
                # try:

                #     gl_accounts = await SAPApiClient.get_gl_master(config)

                #     for g in gl_accounts:

                #         await SapMasterService.save_gl_master(
                #             conn,
                #             schema,
                #             g,
                #             schema_id,
                #             user_id
                #         )

                #     await log.log_success(
                #         schema,
                #         schema_id,
                #         "GLAccounts",
                #         "30 min GL sync success",
                #         user_id
                #     )

                # except Exception as e:

                #     await log.log_error(
                #         schema,
                #         schema_id,
                #         "GLAccounts",
                #         str(e),
                #         user_id
                #     )

                # # ===================================
                # # WAREHOUSE (FULL)
                # # ===================================
                # try:

                #     warehouses = await SAPApiClient.get_warehouses_all(config)

                #     for w in warehouses:

                #         await SapMasterService.save_warehouse(
                #             conn,
                #             schema,
                #             w,
                #             schema_id,
                #             str(w.get("BusinessPlaceID")),
                #             user_id
                #         )

                #     await log.log_success(
                #         schema,
                #         schema_id,
                #         "Warehouse",
                #         "30 min Warehouse sync success",
                #         user_id
                #     )

                # except Exception as e:

                #     await log.log_error(
                #         schema,
                #         schema_id,
                #         "Warehouse",
                #         str(e),
                #         user_id
                #     )

                # # ===================================
                # # BIN (FULL)
                # # ===================================
                # try:

                #     bins = await SAPApiClient.get_bins_all(config)

                #     for b in bins:

                #         await SapMasterService.save_bin(
                #             conn,
                #             schema,
                #             b,
                #             schema_id,
                #             user_id
                #         )

                #     await log.log_success(
                #         schema,
                #         schema_id,
                #         "Bin",
                #         "30 min Bin sync success",
                #         user_id
                #     )

                # except Exception as e:

                #     await log.log_error(
                #         schema,
                #         schema_id,
                #         "Bin",
                #         str(e),
                #         user_id
                #     )

                # # ===================================
                # # MERCHANT ID (FULL)
                # # ===================================
                # try:

                #     merchant_ids = await SAPApiClient.get_merchant_ids_all(config)

                #     for m in merchant_ids:

                #         await SapMasterService.save_merchant_id(
                #             conn,
                #             schema,
                #             m,
                #             schema_id,
                #             user_id
                #         )

                #     await log.log_success(
                #         schema,
                #         schema_id,
                #         "MerchantID",
                #         "30 min Merchant sync success",
                #         user_id
                #     )

                # except Exception as e:

                #     await log.log_error(
                #         schema,
                #         schema_id,
                #         "MerchantID",
                #         str(e),
                #         user_id
                #     )

                # ===================================
                # ITEM (INCREMENTAL)
                # ===================================
                try:

                    await item_incremental_sync(
                        conn,
                        schema_id
                    )

                except Exception:

                    logger.exception(
                        f"Item Incremental Sync failed for {schema_id}"
                    )

                # ===================================
                # BUSINESS PARTNER (INCREMENTAL)
                # ===================================
                try:

                    await bp_incremental_sync(
                        conn,
                        schema_id
                    )

                except Exception:

                    logger.exception(
                        f"Business Partner Incremental Sync failed for {schema_id}"
                    )

            except Exception:

                logger.exception(
                    f"30 minute sync failed for {schema_id}"
                )

    await asyncio.gather(
        *[
            run_for_tenant(t["schema_id"])
            for t in tenants
        ]
    )

    logger.info("30 Minute Master Sync Completed")

# ===================================
# BRANCH FULL SYNC
# ===================================
async def branch_sync(
    conn,
    schema_id
):

    schema = schema_id

    log = LogService(conn)

    print("=" * 60)
    print("BRANCH SYNC STARTED")
    print("SCHEMA =", schema_id)
    print("=" * 60)

    try:

        # --------------------------
        # SAP LOGIN
        # --------------------------
        config = await get_sap_config_by_schema(
            conn,
            schema_id
        )

        user_id = config["user_id"]

        await SAPApiClient.login(config)

        # --------------------------
        # FETCH FROM SAP
        # --------------------------
        branches = await SAPApiClient.get_branches_all(
            config
        )

        total = 0

        for branch in branches:

            await SapMasterService.save_branch(
                conn,
                schema,
                branch,
                schema_id,
                user_id
            )

            total += 1

        # --------------------------
        # SUCCESS LOG
        # --------------------------
        await log.log_success(
            schema=schema,
            schema_id=schema_id,
            type="Branch",
            msg=f"{total} Branches synced",
            created_by=user_id
        )

        logger.info(
            f"Branch Sync Completed : {total}"
        )

    except Exception as e:

        logger.exception(
            "Branch Sync Failed"
        )

        await log.log_error(
            schema=schema,
            schema_id=schema_id,
            type="Branch",
            msg=str(e),
            created_by=user_id if "user_id" in locals() else None
        )

        raise

# ===================================
# TRIGGER BRANCH SYNC
# ===================================
async def trigger_branch_sync(
    db_pool,
    schema_id
):

    async with db_pool.acquire() as conn:

        await branch_sync(
            conn,
            schema_id
        )
# ===================================
# BANK FULL SYNC
# ===================================
async def bank_sync(
    conn,
    schema_id
):

    schema = schema_id

    log = LogService(conn)

    print("=" * 60)
    print("BANK SYNC STARTED")
    print("SCHEMA =", schema_id)
    print("=" * 60)

    try:

        # --------------------------
        # SAP LOGIN
        # --------------------------
        config = await get_sap_config_by_schema(
            conn,
            schema_id
        )

        user_id = config["user_id"]

        await SAPApiClient.login(config)

        # --------------------------
        # FETCH FROM SAP
        # --------------------------
        banks = await SAPApiClient.get_banks_all(
            config
        )

        total = 0

        for bank in banks:

            await SapMasterService.save_bank(
                conn,
                schema,
                bank,
                schema_id,
                user_id
            )

            total += 1

        # --------------------------
        # SUCCESS LOG
        # --------------------------
        await log.log_success(
            schema=schema,
            schema_id=schema_id,
            type="Bank",
            msg=f"{total} Banks synced",
            created_by=user_id
        )

        logger.info(
            f"Bank Sync Completed : {total}"
        )

    except Exception as e:

        logger.exception(
            "Bank Sync Failed"
        )

        await log.log_error(
            schema=schema,
            schema_id=schema_id,
            type="Bank",
            msg=str(e),
            created_by=user_id if "user_id" in locals() else None
        )

        raise
# ===================================
# TRIGGER BANK SYNC
# ===================================
async def trigger_bank_sync(
    db_pool,
    schema_id
):

    async with db_pool.acquire() as conn:

        await bank_sync(
            conn,
            schema_id
        )
# ===================================
# GL FULL SYNC
# ===================================
async def gl_sync(
    conn,
    schema_id
):

    schema = schema_id

    log = LogService(conn)

    print("=" * 60)
    print("GL SYNC STARTED")
    print("SCHEMA =", schema_id)
    print("=" * 60)

    try:

        # --------------------------
        # SAP LOGIN
        # --------------------------
        config = await get_sap_config_by_schema(
            conn,
            schema_id
        )

        user_id = config["user_id"]

        await SAPApiClient.login(config)

        # --------------------------
        # FETCH FROM SAP
        # --------------------------
        gl_accounts = await SAPApiClient.get_gl_master(
            config
        )

        total = 0

        for gl in gl_accounts:

            await SapMasterService.save_gl_master(
                conn,
                schema,
                gl,
                schema_id,
                user_id
            )

            total += 1

        # --------------------------
        # SUCCESS LOG
        # --------------------------
        await log.log_success(
            schema=schema,
            schema_id=schema_id,
            type="GLAccounts",
            msg=f"{total} GL Accounts synced",
            created_by=user_id
        )

        logger.info(
            f"GL Sync Completed : {total}"
        )

    except Exception as e:

        logger.exception(
            "GL Sync Failed"
        )

        await log.log_error(
            schema=schema,
            schema_id=schema_id,
            type="GLAccounts",
            msg=str(e),
            created_by=user_id if "user_id" in locals() else None
        )

        raise
# ===================================
# TRIGGER GL SYNC
# ===================================
async def trigger_gl_sync(
    db_pool,
    schema_id
):

    async with db_pool.acquire() as conn:

        await gl_sync(
            conn,
            schema_id
        )
# ===================================
# WAREHOUSE FULL SYNC
# ===================================
async def warehouse_sync(
    conn,
    schema_id
):

    schema = schema_id

    log = LogService(conn)

    print("=" * 60)
    print("WAREHOUSE SYNC STARTED")
    print("SCHEMA =", schema_id)
    print("=" * 60)

    try:

        # --------------------------
        # SAP LOGIN
        # --------------------------
        config = await get_sap_config_by_schema(
            conn,
            schema_id
        )

        user_id = config["user_id"]

        await SAPApiClient.login(config)

        # --------------------------
        # FETCH FROM SAP
        # --------------------------
        warehouses = await SAPApiClient.get_warehouses_all(
            config
        )

        total = 0

        for warehouse in warehouses:

            await SapMasterService.save_warehouse(
                conn,
                schema,
                warehouse,
                schema_id,
                str(warehouse.get("BusinessPlaceID")),
                user_id
            )

            total += 1

        # --------------------------
        # SUCCESS LOG
        # --------------------------
        await log.log_success(
            schema=schema,
            schema_id=schema_id,
            type="Warehouse",
            msg=f"{total} Warehouses synced",
            created_by=user_id
        )

        logger.info(
            f"Warehouse Sync Completed : {total}"
        )

    except Exception as e:

        logger.exception(
            "Warehouse Sync Failed"
        )

        await log.log_error(
            schema=schema,
            schema_id=schema_id,
            type="Warehouse",
            msg=str(e),
            created_by=user_id if "user_id" in locals() else None
        )

        raise

# ===================================
# TRIGGER WAREHOUSE SYNC
# ===================================
async def trigger_warehouse_sync(
    db_pool,
    schema_id
):

    async with db_pool.acquire() as conn:

        await warehouse_sync(
            conn,
            schema_id
        )

# ===================================
# BIN FULL SYNC
# ===================================
async def bin_sync(
    conn,
    schema_id
):

    schema = schema_id

    log = LogService(conn)

    print("=" * 60)
    print("BIN SYNC STARTED")
    print("SCHEMA =", schema_id)
    print("=" * 60)

    try:

        # --------------------------
        # SAP LOGIN
        # --------------------------
        config = await get_sap_config_by_schema(
            conn,
            schema_id
        )

        user_id = config["user_id"]

        await SAPApiClient.login(config)

        # --------------------------
        # FETCH FROM SAP
        # --------------------------
        bins = await SAPApiClient.get_bins_all(
            config
        )

        total = 0

        for bin_data in bins:

            await SapMasterService.save_bin(
                conn,
                schema,
                bin_data,
                schema_id,
                user_id
            )

            total += 1

        # --------------------------
        # SUCCESS LOG
        # --------------------------
        await log.log_success(
            schema=schema,
            schema_id=schema_id,
            type="Bin",
            msg=f"{total} Bins synced",
            created_by=user_id
        )

        logger.info(
            f"Bin Sync Completed : {total}"
        )

    except Exception as e:

        logger.exception(
            "Bin Sync Failed"
        )

        await log.log_error(
            schema=schema,
            schema_id=schema_id,
            type="Bin",
            msg=str(e),
            created_by=user_id if "user_id" in locals() else None
        )

        raise

# ===================================
# TRIGGER BIN SYNC
# ===================================
async def trigger_bin_sync(
    db_pool,
    schema_id
):

    async with db_pool.acquire() as conn:

        await bin_sync(
            conn,
            schema_id
        )

# ===================================
# MERCHANT MASTER FULL SYNC
# ===================================
async def merchant_sync(
    conn,
    schema_id
):

    schema = schema_id

    log = LogService(conn)

    print("=" * 60)
    print("MERCHANT MASTER SYNC STARTED")
    print("SCHEMA =", schema_id)
    print("=" * 60)

    try:

        # --------------------------
        # SAP LOGIN
        # --------------------------
        config = await get_sap_config_by_schema(
            conn,
            schema_id
        )

        user_id = config["user_id"]

        await SAPApiClient.login(config)

        # --------------------------
        # FETCH FROM SAP
        # --------------------------
        merchants = await SAPApiClient.get_merchant_ids_all(
            config
        )

        total = 0

        for merchant in merchants:

            await SapMasterService.save_merchant_id(
                conn,
                schema,
                merchant,
                schema_id,
                user_id
            )

            total += 1

        # --------------------------
        # SUCCESS LOG
        # --------------------------
        await log.log_success(
            schema=schema,
            schema_id=schema_id,
            type="MerchantID",
            msg=f"{total} Merchant IDs synced",
            created_by=user_id
        )

        logger.info(
            f"Merchant Master Sync Completed : {total}"
        )

    except Exception as e:

        logger.exception(
            "Merchant Master Sync Failed"
        )

        await log.log_error(
            schema=schema,
            schema_id=schema_id,
            type="MerchantID",
            msg=str(e),
            created_by=user_id if "user_id" in locals() else None
        )

        raise
# ===================================
# TRIGGER MERCHANT MASTER SYNC
# ===================================
async def trigger_merchant_sync(
    db_pool,
    schema_id
):

    async with db_pool.acquire() as conn:

        await merchant_sync(
            conn,
            schema_id
        )

# ===================================
# ITEM GROUP FULL SYNC
# ===================================
async def item_group_sync(
    conn,
    schema_id
):

    schema = schema_id

    log = LogService(conn)

    print("=" * 60)
    print("ITEM GROUP SYNC STARTED")
    print("SCHEMA =", schema_id)
    print("=" * 60)

    try:

        # --------------------------
        # SAP LOGIN
        # --------------------------
        config = await get_sap_config_by_schema(
            conn,
            schema_id
        )

        user_id = config["user_id"]

        await SAPApiClient.login(config)

        # --------------------------
        # FETCH FROM SAP
        # --------------------------
        item_groups = await SAPApiClient.get_item_groups_all(
            config
        )

        total = 0

        for ig in item_groups:

            await SapMasterService.save_item_group(
                conn,
                schema,
                ig,
                schema_id,
                user_id
            )

            total += 1

        # --------------------------
        # SUCCESS LOG
        # --------------------------
        await log.log_success(
            schema=schema,
            schema_id=schema_id,
            type="ItemGroup",
            msg=f"{total} Item Groups synced",
            created_by=user_id
        )

        logger.info(
            f"Item Group Sync Completed : {total}"
        )

    except Exception as e:

        logger.exception(
            "Item Group Sync Failed"
        )

        await log.log_error(
            schema=schema,
            schema_id=schema_id,
            type="ItemGroup",
            msg=str(e),
            created_by=user_id if "user_id" in locals() else None
        )

        raise

# ===================================
# TRIGGER ITEM GROUP SYNC
# ===================================
async def trigger_item_group_sync(
    db_pool,
    schema_id
):

    async with db_pool.acquire() as conn:

        await item_group_sync(
            conn,
            schema_id
        )

# ===================================
# BP FULL SYNC
# ===================================
async def bp_full_sync(
    conn,
    schema_id
):
    schema = schema_id
    log = LogService(conn)

    print("=" * 60)
    print("BP FULL SYNC STARTED")
    print("SCHEMA =", schema_id)
    print("=" * 60)

    try:
        config = await get_sap_config_by_schema(
            conn,
            schema_id
        )
        user_id = config["user_id"]
        await SAPApiClient.login(config)

        total = 0
        async for bp_chunk in SAPApiClient.get_bp_all(
            config
        ):
            await SapBPService.save_bulk_bp(
                conn,
                schema,
                bp_chunk,
                user_id,
                schema_id
            )
            total += len(bp_chunk)
            if total % 5000 == 0:
                logger.info(f"[{schema_id}] Total BPs synced: {total}")

        await log.log_success(
            schema=schema,
            schema_id=schema_id,
            type="BusinessPartner",
            msg=f"{total} Business Partners full synced",
            created_by=user_id
        )
        logger.info(f"BP Full Sync Completed : {total}")

    except Exception as e:
        logger.exception("BP Full Sync Failed")
        await log.log_error(
            schema=schema,
            schema_id=schema_id,
            type="BusinessPartner",
            msg=str(e),
            created_by=user_id if "user_id" in locals() else None
        )
        raise


async def trigger_bp_full_sync(
    db_pool,
    schema_id
):
    async with db_pool.acquire() as conn:
        await bp_full_sync(
            conn,
            schema_id
        )


# ===================================
# ITEM FULL SYNC
# ===================================
async def item_full_sync(
    conn,
    schema_id
):
    schema = schema_id
    log = LogService(conn)

    print("=" * 60)
    print("ITEM FULL SYNC STARTED")
    print("SCHEMA =", schema_id)
    print("=" * 60)

    try:
        config = await get_sap_config_by_schema(
            conn,
            schema_id
        )
        user_id = config["user_id"]
        await SAPApiClient.login(config)

        total = 0
        async for page in SAPApiClient.get_items_all(
            config
        ):
            await SapMasterService.save_item(
                conn,
                schema,
                page,
                schema_id,
                user_id
            )
            total += len(page)
            if total % 5000 == 0:
                logger.info(f"[{schema_id}] Total Items synced: {total}")

        await log.log_success(
            schema=schema,
            schema_id=schema_id,
            type="Item",
            msg=f"{total} Items full synced",
            created_by=user_id
        )
        logger.info(f"Item Full Sync Completed : {total}")

    except Exception as e:
        logger.exception("Item Full Sync Failed")
        await log.log_error(
            schema=schema,
            schema_id=schema_id,
            type="Item",
            msg=str(e),
            created_by=user_id if "user_id" in locals() else None
        )
        raise


async def trigger_item_full_sync(
    db_pool,
    schema_id
):
    async with db_pool.acquire() as conn:
        await item_full_sync(
            conn,
            schema_id
        )

# ===================================
# START SCHEDULER
# ===================================
def start_scheduler(db_pool):

    scheduler.add_job(
        sync_sap_data,
        "cron",
        hour=2,
        minute=30,
        args=[db_pool],
        id="sap_sync_job",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600
    )

    scheduler.add_job(
        process_pending_upi_payments,
        trigger="interval",
        minutes=15,
        args=[db_pool],
        id="incoming_payment_sap_posting",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300
    )

    scheduler.add_job(
        incremental_sync_data,
        trigger="interval",
        minutes=30,
        args=[db_pool],
        id="incremental_sync_job",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300
    )

    scheduler.start()

