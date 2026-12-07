import json
import copy
from datetime import datetime
from asyncpg import Connection
from fastapi import HTTPException
from app.Integration.sap_api_client import SAPApiClient
from app.config.config_service import get_sap_config_by_schema
from app.scheduler.log_service import LogService


def _truncate_str(value, max_len: int):
    """Safely truncate string values to match DB column length limits."""
    if value is None:
        return None
    return str(value)[:max_len]


class InventoryService:

    # =====================================
    # WAREHOUSES
    # =====================================
    @staticmethod
    async def get_warehouses(
        conn: Connection,
        tenant_schema: str,
        search: str = "",
        user_id: str = None,
        role: str = None
    ):

        user_warehouses = None
        if user_id and role not in ["Admin", "SuperAdmin"]:
            user_row = await conn.fetchrow(
                f"""
                SELECT warehouse_code
                FROM "{tenant_schema}".ik_users
                WHERE user_id = $1
                """,
                user_id
            )
            if user_row and user_row.get("warehouse_code"):
                wh_data = user_row["warehouse_code"]
                wh_list = json.loads(wh_data) if isinstance(wh_data, str) else wh_data
                if isinstance(wh_list, list) and len(wh_list) > 0:
                    user_warehouses = [str(x) for x in wh_list if x]

        params = [f"%{search}%"]
        conditions = [
            "(warehouse_code ILIKE $1 OR warehouse_name ILIKE $1)",
            "is_active = TRUE"
        ]

        if user_warehouses:
            params.append(user_warehouses)
            conditions.append(f"warehouse_code = ANY(${len(params)})")

        where_clause = " AND ".join(conditions)

        query = f"""
            SELECT
                warehouse_code,
                warehouse_name,
                city,
                state,
                country,
                branch_id,
                is_bin_activated,
                is_active,
                created_at,
                updated_at
            FROM "{tenant_schema}".ik_warehouse
            WHERE {where_clause}
            ORDER BY warehouse_name
        """

        return await conn.fetch(
            query,
            *params
        )

    # =====================================
    # ITEM GROUPS
    # =====================================
    @staticmethod
    async def get_item_groups(
        conn: Connection,
        tenant_schema: str,
        search: str = "",
        user_id: str = None,
        role: str = None
    ):

        user_item_groups = None
        if user_id and role not in ["Admin", "SuperAdmin"]:
            user_row = await conn.fetchrow(
                f"""
                SELECT item_group_code
                FROM "{tenant_schema}".ik_users
                WHERE user_id = $1
                """,
                user_id
            )
            if user_row and user_row.get("item_group_code"):
                ig_data = user_row["item_group_code"]
                ig_list = json.loads(ig_data) if isinstance(ig_data, str) else ig_data
                if isinstance(ig_list, list) and len(ig_list) > 0:
                    user_item_groups = [str(x) for x in ig_list if x]

        params = [f"%{search}%"]
        conditions = [
            "(item_group_code ILIKE $1 OR item_group_name ILIKE $1)",
            "is_active = TRUE"
        ]

        if user_item_groups:
            params.append(user_item_groups)
            conditions.append(f"item_group_code = ANY(${len(params)})")

        where_clause = " AND ".join(conditions)

        query = f"""
            SELECT
                item_group_code,
                item_group_name,
                is_active,
                created_at,
                created_by,
                updated_at,
                updated_by,
                schema_id
            FROM "{tenant_schema}".ik_item_group
            WHERE {where_clause}
            ORDER BY item_group_name
        """

        return await conn.fetch(
            query,
            *params
        )

    # =====================================
    # ITEMS
    # =====================================
    @staticmethod
    async def get_items(
        conn: Connection,
        tenant_schema: str,
        search: str = "",
        user_id: str = None,
        role: str = None,
        warehouse_code: str = "",
        item_group_code: str = ""
    ):

        user_item_groups = None
        user_warehouses = None

        if user_id and role not in ["Admin", "SuperAdmin"]:
            user_row = await conn.fetchrow(
                f"""
                SELECT item_group_code, warehouse_code
                FROM "{tenant_schema}".ik_users
                WHERE user_id = $1
                """,
                user_id
            )
            if user_row:
                if user_row.get("item_group_code"):
                    ig_data = user_row["item_group_code"]
                    ig_list = json.loads(ig_data) if isinstance(ig_data, str) else ig_data
                    if isinstance(ig_list, list) and len(ig_list) > 0:
                        user_item_groups = [str(x) for x in ig_list if x]

                if user_row.get("warehouse_code"):
                    wh_data = user_row["warehouse_code"]
                    wh_list = json.loads(wh_data) if isinstance(wh_data, str) else wh_data
                    if isinstance(wh_list, list) and len(wh_list) > 0:
                        user_warehouses = [str(x) for x in wh_list if x]

        params = [f"%{search}%"]
        conditions = [
            "(item_code ILIKE $1 OR item_name ILIKE $1)",
            "(valid = 'tYES' OR valid = 'Y' OR valid IS NULL OR valid = '')"
        ]

        # Prepare item group filters (supports comma-separated, codes, and names)
        ig_filters = []
        if item_group_code:
            if isinstance(item_group_code, str):
                ig_filters = [str(x).strip() for x in item_group_code.split(",") if str(x).strip()]
            elif isinstance(item_group_code, list):
                ig_filters = [str(x).strip() for x in item_group_code if str(x).strip()]
        elif user_item_groups:
            ig_filters = user_item_groups

        if ig_filters:
            resolved_ig = []
            for ig in ig_filters:
                if not ig.isdigit():
                    # Resolve group name to code if name was passed
                    code = await conn.fetchval(
                        f"""
                        SELECT item_group_code 
                        FROM "{tenant_schema}".ik_item_group 
                        WHERE item_group_name ILIKE $1 
                        LIMIT 1
                        """,
                        ig
                    )
                    if code:
                        resolved_ig.append(str(code).strip())
                    else:
                        resolved_ig.append(ig)
                else:
                    resolved_ig.append(ig)

            params.append(resolved_ig)
            conditions.append(f"TRIM(CAST(item_group_code AS TEXT)) = ANY(${len(params)})")

        # Prepare warehouse filters
        if warehouse_code:
            wh_filters = [str(x).strip() for x in str(warehouse_code).split(",") if str(x).strip()]
            if wh_filters:
                params.append(wh_filters)
                conditions.append(f"TRIM(CAST(default_warehouse AS TEXT)) = ANY(${len(params)})")
        elif user_warehouses:
            params.append(user_warehouses)
            conditions.append(f"(TRIM(CAST(default_warehouse AS TEXT)) = ANY(${len(params)}) OR default_warehouse IS NULL OR default_warehouse = '')")

        where_clause = " AND ".join(conditions)

        query = f"""
            SELECT
                item_code,
                item_name,
                item_group_code,
                inventory_item,
                sales_item,
                purchase_item,
                default_warehouse,
                manage_serial,
                manage_batch,
                valid,
                created_at,
                updated_at
            FROM "{tenant_schema}".ik_item
            WHERE {where_clause}
            ORDER BY item_name
        """

        return await conn.fetch(
            query,
            *params
        )

    # =====================================
    # SERIAL NUMBERS
    # =====================================
    @staticmethod
    async def get_serial_numbers(
        conn: Connection,
        tenant_schema: str,
        item_code: str,
        whs_code: str
    ):

        config = await get_sap_config_by_schema(
            conn,
            tenant_schema
        )

        data = await SAPApiClient.get_serial_numbers(
            config,
            item_code,
            whs_code
        )

        rows = data.get("value", []) if isinstance(data, dict) else data

        filtered_rows = [
            row
            for row in rows
            if (
                float(row.get("AvailableQty", 0))
                - float(
                    row.get(
                        "QunatityOut",
                        row.get("QuantityOut", 0)
                    )
                )
            ) > 0
        ]

        return filtered_rows


    # =====================================
    # BATCH NUMBERS
    # =====================================
    @staticmethod
    async def get_batch_numbers(
        conn: Connection,
        tenant_schema: str,
        item_code: str,
        whs_code: str
    ):

        config = await get_sap_config_by_schema(
            conn,
            tenant_schema
        )

        data = await SAPApiClient.get_batch_numbers(
            config,
            item_code,
            whs_code
        )

        rows = data.get("value", data)

        filtered_rows = [
            row
            for row in rows
            if (
                float(row.get("AvailableQty", 0))
                - float(row.get("QuantityOut", 0))
            ) > 0
        ]

        return filtered_rows

    @staticmethod
    async def create_stock_transfer(
        request,
        payload,
        db_pool,
        current_user
    ):

        import copy
        from fastapi import HTTPException

        tenant_schema = request.state.schema

        user_id = str(
            current_user["user_id"]
        )

        async with db_pool.acquire() as conn:
            async with conn.transaction():

                # =====================================
                # GENERATE TRANSFER ID
                # =====================================

                seq = await conn.fetchval(f"""
                    SELECT nextval(
                        '"{tenant_schema}".ik_inventory_transfer_seq'
                    )
                """)

                transfer_id = (
                    f"INVTH_{seq}"
                )
    
                doc_date = (
                    datetime.strptime(
                        payload["DocDate"],
                        "%Y-%m-%d"
                    ).date()
                    if payload.get("DocDate")
                    else None
                )

                due_date = (
                    datetime.strptime(
                        payload["DueDate"],
                        "%Y-%m-%d"
                    ).date()
                    if payload.get("DueDate")
                    else None
                )

                tax_date = (
                    datetime.strptime(
                        payload["TaxDate"],
                        "%Y-%m-%d"
                    ).date()
                    if payload.get("TaxDate")
                    else None
                )

                itr_id = payload.get("U_IKOPID")

                base_type = (
                    "ITR"
                    if itr_id
                    else None
                )

                # =====================================
                # GET BRANCH FROM FROM WAREHOUSE
                # =====================================

                branch = await InventoryService.get_branch_by_warehouse(
                    conn=conn,
                    tenant_schema=tenant_schema,
                    warehouse_code=payload.get("FromWarehouse")
                )

                if not branch:
                    raise HTTPException(
                        status_code=400,
                        detail="Invalid From Warehouse"
                    )

                branch_name = branch["branch_name"]
                branch_id = str(branch["branch_id"])
                # =====================================
                # INSERT HEADER
                # =====================================

                await conn.execute(f"""
                    INSERT INTO
                    "{tenant_schema}".ik_it_header
                    (
                        it_id,
                        doc_date,
                        due_date,
                        it_date,
                        branch,
                        branch_id,
                        customer_code,
                        customer_name,
                        from_wh_code,
                        to_wh_code,
                        remarks,
                        journal_remarks,
                        driver_name,
                        oil,
                        kilometer,
                        purpose,
                        base_id,
                        base_type,
                        created_by,
                        updated_by,
                        schema_id,
                        sap_status,
                        status
                    )
                    VALUES
                    (
                        $1,$2,$3,$4,
                        $5,$6,
                        $7,$8,
                        $9,$10,
                        $11,$12,
                        $13,$14,$15,$16,
                        $17,$18,
                        $19,$19,$20,
                        'Pending',
                        'Open'
                    )
                """,

                    transfer_id,

            

                    doc_date,
                    due_date,
                    tax_date,

                    branch_name,
                    branch_id,

                    payload.get("CardCode"),
                    payload.get("CardName"),

                    payload.get("FromWarehouse"),
                    payload.get("ToWarehouse"),

                    payload.get("Comments"),
                    payload.get("Comments"),
                    payload.get("U_IKDN"),
                    payload.get("U_IKOIL"),
                    payload.get("U_IKKMS"),
                    payload.get("U_IKPP"),

                    itr_id,         # base_id
                    base_type, 


                    user_id,
                    tenant_schema
                )

                # =====================================
                # INSERT LINES
                # =====================================

                for line in payload.get(
                    "StockTransferLines",
                    []
                ):

                    line_seq = await conn.fetchval(f"""
                        SELECT nextval(
                            '"{tenant_schema}".ik_inventory_transfer_line_seq'
                        )
                    """)

                    line_id = (
                        f"INTIL_{line_seq}"
                    )

                    serials = line.get(
                        "SerialNumbers",
                        []
                    )

                    batches = line.get(
                        "BatchNumbers",
                        []
                    )

                    serial_line_ids = []
                    batch_line_ids = []

                    await conn.execute(f"""
                        INSERT INTO
                        "{tenant_schema}".ik_it_item_line
                        (
                            it_item_line_id,
                            it_id,
                            item_code,
                            item_name,
                            from_wh_code,
                            to_wh_code,
                            qty,
                            manage_serial,
                            manage_batch,
                            created_by,
                            updated_by,
                            schema_id
                        )
                        VALUES
                        (
                            $1,$2,$3,$4,
                            $5,$6,$7,
                            $8,$9,
                            $10,$10,$11
                        )
                    """,

                        line_id,
                        transfer_id,

                        line.get("ItemCode"),
                        _truncate_str(line.get("ItemDescription"), 100),

                        line.get(
                            "FromWarehouseCode"
                        ),

                        line.get(
                            "WarehouseCode"
                        ),

                        line.get("Quantity"),

                        "Y" if serials else "N",
                        "Y" if batches else "N",

                        user_id,
                        tenant_schema
                    )

                    # ==========================
                    # SERIALS
                    # ==========================

                    for serial in serials:

                        serial_seq = await conn.fetchval(f"""
                            SELECT nextval(
                                '"{tenant_schema}".ik_inventory_transfer_serial_seq'
                            )
                        """)

                        serial_id = (
                            f"INTSL_{serial_seq}"
                        )
                        serial_line_ids.append(serial_id)

                        await conn.execute(f"""
                            INSERT INTO
                            "{tenant_schema}".ik_it_serial_line
                            (
                                it_serial_line_id,
                                it_item_line_id,
                                it_id,
                                item_code,
                                internal_serial_number,
                                quantity,
                                from_wh_code,
                                to_wh_code,
                                created_by,
                                schema_id
                            )
                            VALUES
                            (
                                $1,$2,$3,$4,$5,
                                $6,$7,$8,$9,$10
                            )
                        """,

                            serial_id,
                            line_id,
                            transfer_id,

                            line.get("ItemCode"),

                            serial.get(
                                "InternalSerialNumber"
                            ),

                            serial.get(
                                "Quantity"
                            ),

                            line.get(
                                "FromWarehouseCode"
                            ),

                            line.get(
                                "WarehouseCode"
                            ),

                            user_id,
                            tenant_schema
                        )

                    # ==========================
                    # BATCHES
                    # ==========================

                    for batch in batches:

                        batch_seq = await conn.fetchval(f"""
                            SELECT nextval(
                                '"{tenant_schema}".ik_inventory_transfer_batch_seq'
                            )
                        """)

                        batch_id = (
                            f"INTBL_{batch_seq}"
                        )
                        batch_line_ids.append(batch_id)
                        await conn.execute(f"""
                            INSERT INTO
                            "{tenant_schema}".ik_it_batch_line
                            (
                                it_batch_line_id,
                                it_item_line_id,
                                it_id,
                                item_code,
                                batch_number,
                                quantity,
                                from_wh_code,
                                to_wh_code,
                                created_by,
                                schema_id
                            )
                            VALUES
                            (
                                $1,$2,$3,$4,$5,
                                $6,$7,$8,$9,$10
                            )
                        """,

                            batch_id,
                            line_id,
                            transfer_id,

                            line.get("ItemCode"),

                            batch.get(
                                "BatchNumber"
                            ),

                            batch.get(
                                "Quantity"
                            ),

                            line.get(
                                "FromWarehouseCode"
                            ),

                            line.get(
                                "WarehouseCode"
                            ),

                            user_id,
                            tenant_schema
                        )

                    bin_allocations = line.get(
                        "StockTransferLinesBinAllocations",
                        []
                    )

                    for bin_row in bin_allocations:

                        bin_seq = await conn.fetchval(f"""
                            SELECT nextval(
                                '"{tenant_schema}".ik_inventory_transfer_bin_seq'
                            )
                        """)

                        bin_line_id = f"INTBN_{bin_seq}"

                        direction = (
                            "1"
                            if bin_row.get("BinActionType") == "batFromWarehouse"
                            else "0"
                        )

                        is_serial = "Yes" if serials else "No"
                        is_batch = "Yes" if batches else "No"

                        baseline = bin_row.get(
                            "SerialAndBatchNumbersBaseLine",
                            0
                        )

                        it_srbt_line_id = None

                        if serials and len(serial_line_ids) > baseline:
                            it_srbt_line_id = serial_line_ids[baseline]

                        elif batches and len(batch_line_ids) > baseline:
                            it_srbt_line_id = batch_line_ids[baseline]

                        await conn.execute(f"""
                            INSERT INTO
                            "{tenant_schema}".ik_it_bin_line
                            (
                                it_bin_line_id,
                                it_id,
                                it_item_line_id,
                                is_serial,
                                is_batch,
                                it_srbt_line_id,
                                direction,
                                wh_code,
                                bin_id,
                                qty,
                                created_by,
                                updated_by,
                                schema_id
                            )
                            VALUES
                            (
                                $1,$2,$3,$4,$5,
                                $6,$7,$8,$9,$10,
                                $11,$11,$12
                            )
                        """,

                            bin_line_id,
                            transfer_id,
                            line_id,

                            is_serial,
                            is_batch,

                            it_srbt_line_id,

                            direction,

                            line.get("FromWarehouseCode")
                            if direction == "1"
                            else line.get("WarehouseCode"),

                            bin_row.get("BinAbsEntry"),

                            bin_row.get("Quantity"),

                            user_id,
                            tenant_schema
                        )

                # =====================================
                # POST TO SAP
                # =====================================

                config = await get_sap_config_by_schema(
                    conn,
                    tenant_schema
                )

                sap_payload = copy.deepcopy(
                    payload
                )

                try:

                    print("===================================")
                    print("SAP STOCK TRANSFER PAYLOAD")
                    print("===================================")
                    print(sap_payload)

                    sap_response = await SAPApiClient.post_stock_transfer(
                        config,
                        sap_payload
                    )

                    log_service = LogService(conn)

                    await log_service.log_success(
                        schema=tenant_schema,
                        schema_id=tenant_schema,
                        type="StockTransfer",
                        msg=f"Stock Transfer Posted : {transfer_id}",
                        payload=sap_payload,
                        created_by=current_user["user_id"]
                    )

                    print("===================================")
                    print("SAP STOCK TRANSFER RESPONSE")
                    print("===================================")
                    print(sap_response)

                    itr_id = payload.get("U_IKOPID")

                    if itr_id:
                        await conn.execute(f"""
                            UPDATE
                            "{tenant_schema}".ik_itr_header
                            SET
                                status = 'Close',
                                updated_at = NOW(),
                                updated_by = $1
                            WHERE itr_id = $2
                        """,
                            user_id,
                            itr_id
                        )

                    await conn.execute(f"""
                        UPDATE "{tenant_schema}".ik_it_header
                        SET
                            sap_docentry = $1,
                            sap_docnum = $2,
                            series_id = $3,
                            journal_remarks = $4,
                            sap_status = 'Posted',
                            status = 'Close',
                            updated_at = NOW(),
                            updated_by = $5
                        WHERE it_id = $6
                        """,
                            str(sap_response.get("DocEntry")),
                            str(sap_response.get("DocNum")),
                            sap_response.get("Series"),
                            sap_response.get("JournalMemo"),
                            user_id,
                            transfer_id
                        )

                    return {
                        "status": "success",
                        "transfer_id": transfer_id,
                        "sap_docentry": sap_response.get("DocEntry"),
                        "sap_docnum": sap_response.get("DocNum"),
                        "sap_response": sap_response
                    }

                except Exception as e:

                    error_msg = str(e)

                    await conn.execute(f"""
                        UPDATE
                        "{tenant_schema}".ik_it_header
                        SET
                            sap_status = 'Failed',
                            updated_at = NOW(),
                            updated_by = $1
                        WHERE it_id = $2
                    """,
                        user_id,
                        transfer_id
                    )

                    try:

                        async with db_pool.acquire() as log_conn:

                            log_service = LogService(log_conn)

                            await log_service.log_error(
                                schema=tenant_schema,
                                schema_id=tenant_schema,
                                type="StockTransfer",
                                msg=error_msg,
                                payload=sap_payload,
                                created_by=current_user["user_id"]
                            )

                    except Exception as log_ex:

                        print(
                            "LOGGING FAILED:",
                            str(log_ex)
                        )

                    raise HTTPException(
                        status_code=400,
                        detail=f"SAP Stock Transfer Failed: {error_msg}"
                    )
    # =====================================
    # RECENT STOCK TRANSFERS
    # =====================================
    @staticmethod
    async def get_recent_stock_transfers(
        request,
        db_pool,
        current_user,
        limit: int = 20
    ):

        tenant_schema = getattr(
            request.state,
            "schema"
        )

        user_id = str(
            current_user.get("user_id")
        )

        async with db_pool.acquire() as conn:

            rows = await conn.fetch(f'''

                SELECT

                    it_id,

                    it_date,

                    from_wh_code,

                    to_wh_code,

                    sap_docentry,

                    sap_status,

                    status,

                    created_at

                FROM
                "{tenant_schema}".ik_it_header

                WHERE created_by = $1

                ORDER BY created_at DESC

                LIMIT $2

            ''',

                user_id,
                limit
            )

            return {
                "status": "success",
                "count": len(rows),
                "data": [dict(row) for row in rows]
            }

    @staticmethod
    async def create_inventory_transfer_request(
        request,
        data,
        db_pool,
        current_user
    ):

        import json
        from datetime import datetime

        tenant_schema = getattr(
            request.state,
            "schema"
        )

        user_id = str(
            current_user.get("user_id")
        )

        schema_id = tenant_schema

        async with db_pool.acquire() as conn:
            async with conn.transaction():

                # =====================================
                # DEBUG PAYLOAD
                # =====================================

                print("===================================")
                print("INVENTORY TRANSFER REQUEST PAYLOAD")
                print("===================================")
                print(data)

                # =====================================
                # VALIDATION
                # =====================================

                lines = data.get(
                    "StockTransferLines",
                    []
                )

                if not lines:
                    raise Exception(
                        "StockTransferLines required"
                    )

                # =====================================
                # DATE CONVERSION
                # =====================================
                from datetime import datetime
                itr_date = (
                    datetime.strptime(
                        data["DocDate"],
                        "%Y-%m-%d"
                    ).date()
                    if data.get("DocDate")
                    else None
                )

                due_date = (
                    datetime.strptime(
                        data["DueDate"],
                        "%Y-%m-%d"
                    ).date()
                    if data.get("DueDate")
                    else None
                )

                

                doc_date = (
                    datetime.strptime(
                        data.get("TaxDate")
                        or data.get("DocDate"),
                        "%Y-%m-%d"
                    ).date()
                    if (
                        data.get("TaxDate")
                        or data.get("DocDate")
                    )
                    else None
                )

                # =====================================
                # GENERATE ITR ID
                # =====================================

                seq = await conn.fetchval(f'''
                    SELECT nextval(
                        '"{tenant_schema}".ik_inventory_transfer_request_seq'
                    )
                ''')

                itr_id = (
                    f"ITRTH_{seq}"
                )

                print("===================================")
                print("BRANCH DETAILS")
                print("===================================")
                print("BPLID =", data.get("BPLID"))
                print("BPLID TYPE =", type(data.get("BPLID")))
                print("BPLName =", data.get("BPLName"))
                # =====================================
                # INSERT HEADER
                # =====================================

                await conn.execute(f'''
                    INSERT INTO
                    "{tenant_schema}".ik_itr_header
                    (
                        itr_id,
                        itr_date,
                        due_date,
                        doc_date,
                        branch,
                        branch_id,
                        customer_code,
                        customer_name,
                        from_wh_code,
                        to_wh_code,
                        remarks,
                        driver_name,
                        oil,
                        kilometer,
                        purpose,
                        created_by,
                        updated_by,
                        schema_id,
                        sap_status,
                        status
                    )
                    VALUES
                    (
                        $1,$2,$3,$4,
                        $5,$6,
                        $7,$8,
                        $9,$10,
                        $11,
                        $12,$13,$14,$15,
                        $16,$16,$17,
                        'Pending',
                        'Open'
                    )
                ''',

                    itr_id,
                    itr_date,
                    due_date,
                    doc_date,
                    data.get("BPLName"),
                    str(data.get("BPLID"))
                    if data.get("BPLID") is not None
                    else None,
                    data.get("CardCode"),
                    data.get("CardName"),
                    data.get("FromWarehouse"),
                    data.get("ToWarehouse"),
                    data.get("Comments"),
                    data.get("U_IKDN"),
                    data.get("U_IKOIL"),
                    data.get("U_IKKMS"),
                    data.get("U_IKPP"),
                    user_id,
                    schema_id
                )

                # =====================================
                # INSERT ITEM LINES
                # =====================================

                for line in lines:

                    print("================================")
                    print("CURRENT LINE")
                    print(json.dumps(line, indent=4))
                    print("================================")

                    print(
                        "SERIAL NUMBERS =",
                        line.get("SerialNumbers")
                    )

                    line_seq = await conn.fetchval(f'''
                        SELECT nextval(
                            '"{tenant_schema}".ik_inventory_transfer_request_line_seq'
                        )
                    ''')

                    itr_item_line_id = (
                        f"ITRIL_{line_seq}"
                    )

                    await conn.execute(f'''
                        INSERT INTO
                        "{tenant_schema}".ik_itr_item_line
                        (
                            itr_item_line_id,
                            itr_id,
                            item_code,
                            item_name,
                            from_wh_code,
                            to_wh_code,
                            qty,
                            created_by,
                            updated_by,
                            schema_id
                        )
                        VALUES
                        (
                            $1,$2,$3,$4,$5,$6,$7,
                            $8,$8,$9
                        )
                    ''',

                        itr_item_line_id,
                        itr_id,
                        line.get("ItemCode"),
                        _truncate_str(line.get("ItemDescription"), 100),
                        line.get("FromWarehouseCode"),
                        line.get("WarehouseCode"),
                        line.get("Quantity"),
                        user_id,
                        schema_id
                    )

                    # =====================================
                    # INSERT SERIALS
                    # =====================================

                    serials = line.get("SerialNumbers", [])

                    for serial in serials:

                        serial_seq = await conn.fetchval(f'''
                            SELECT nextval(
                                '"{tenant_schema}".ik_inventory_transfer_request_serial_seq'
                            )
                        ''')

                        itr_serial_line_id = f"ITRSL_{serial_seq}"

                        await conn.execute(f'''
                            INSERT INTO
                            "{tenant_schema}".ik_itr_serial_line
                            (
                                itr_serial_line_id,
                                itr_id,
                                itr_item_line_id,
                                serial_no,
                                mnf_serial_no,
                                qty,
                                created_by,
                                updated_by,
                                schema_id
                            )
                            VALUES
                            (
                                $1,$2,$3,$4,$5,$6,$7,$7,$8
                            )
                        ''',
                            itr_serial_line_id,
                            itr_id,
                            itr_item_line_id,
                            serial.get("InternalSerialNumber"),
                            serial.get("ManufacturerSerialNumber"),
                            float(serial.get("Quantity", 1)),
                            user_id,
                            schema_id
                        )

                # =====================================
                # SAP CONFIG
                # =====================================

                config = await get_sap_config_by_schema(
                    conn,
                    tenant_schema
                )

                print("========== FINAL PAYLOAD TO SAP ==========")
                print(json.dumps(data, indent=4))
                print("==========================================")

                try:

                    sap_response = await SAPApiClient.post_inventory_transfer_request(
                        config,
                        data
                    )

                    log_service = LogService(conn)

                    await log_service.log_success(
                        schema=tenant_schema,
                        schema_id=tenant_schema,
                        type="InventoryTransferRequest",
                        msg=f"Inventory Transfer Request Posted : {itr_id}",
                        payload=data,
                        created_by=current_user["user_id"]
                    )

                    print("SAP RESPONSE =", sap_response)

                    # SAP returned error object
                    if (
                        isinstance(sap_response, dict)
                        and sap_response.get("error")
                    ):

                        await conn.execute(f'''
                            UPDATE "{tenant_schema}".ik_itr_header
                            SET
                                sap_status='Failed',
                                updated_at=NOW(),
                                updated_by=$1
                            WHERE itr_id=$2
                        ''',
                            user_id,
                            itr_id
                        )

                        raise HTTPException(
                            status_code=400,
                            detail=sap_response
                        )

                except HTTPException:
                    raise

                except Exception as e:

                    error_msg = str(e)

                    await conn.execute(f'''
                        UPDATE "{tenant_schema}".ik_itr_header
                        SET
                            sap_status='Failed',
                            updated_at=NOW(),
                            updated_by=$1
                        WHERE itr_id=$2
                    ''',
                        user_id,
                        itr_id
                    )

                    try:

                        async with db_pool.acquire() as log_conn:

                            log_service = LogService(log_conn)

                            await log_service.log_error(
                                schema=tenant_schema,
                                schema_id=tenant_schema,
                                type="InventoryTransferRequest",
                                msg=error_msg,
                                payload=data,
                                created_by=current_user["user_id"]
                            )

                    except Exception as log_ex:

                        print(
                            "LOGGING FAILED:",
                            str(log_ex)
                        )

                    raise HTTPException(
                        status_code=400,
                        detail={
                            "status": "error",
                            "itr_id": itr_id,
                            "message": error_msg
                        }
                    )

                # =====================================
                # UPDATE HEADER
                # =====================================

                await conn.execute(f'''
                    UPDATE "{tenant_schema}".ik_itr_header
                    SET
                        sap_docentry=$1,
                        sap_docnum=$2,
                        series_id=$3,
                        journal_remarks=$4,
                        branch=$5,
                        branch_id=$6,
                        sap_status='Posted',
                        status='Open',
                        updated_at=NOW(),
                        updated_by=$7
                    WHERE itr_id=$8
                ''',

                    str(sap_response.get("DocEntry")),
                    str(sap_response.get("DocNum")),
                    sap_response.get("Series"),
                    sap_response.get("JournalMemo"),
                    sap_response.get("BPLName"),
                    str(sap_response.get("BPLID"))
                        if sap_response.get("BPLID")
                        else None,
                    user_id,
                    itr_id
                )

                return {
                    "status": "success",
                    "itr_id": itr_id,
                    "sap_docentry": sap_response.get(
                        "DocEntry"
                    ),
                    "sap_docnum": sap_response.get(
                        "DocNum"
                    ),
                    "sap_response": sap_response
                }

    @staticmethod
    async def is_bin_enabled(
        conn,
        tenant_schema: str,
        whs_code: str
    ):

        config = await get_sap_config_by_schema(
            conn,
            tenant_schema
        )

        data = await SAPApiClient.is_bin_enabled(
            config,
            whs_code
        )

        return data

    @staticmethod
    async def get_bin_details(
        conn,
        tenant_schema: str,
        item_code: str,
        whs_code: str
    ):

        config = await get_sap_config_by_schema(
            conn,
            tenant_schema
        )

        data = await SAPApiClient.get_bin_details(
            config,
            item_code,
            whs_code
        )

        return data

   
    # INVENTORY TRANSFER REQUEST SERIES
    # =====================================
    @staticmethod
    async def get_inventory_transfer_request_series(
        conn,
        tenant_schema: str
    ):

        config = await get_sap_config_by_schema(
            conn,
            tenant_schema
        )

        today = datetime.now().strftime(
            "%Y%m%d"
        )

        return await SAPApiClient.get_inventory_series(
            config=config,
            object_code="1250000001",
            date_f=today,
            date_t=today
        )

    # =====================================
    # STOCK TRANSFER SERIES
    # =====================================
    @staticmethod
    async def get_stock_transfer_series(
        conn,
        tenant_schema: str
    ):

        config = await get_sap_config_by_schema(
            conn,
            tenant_schema
        )

        today = datetime.now().strftime(
            "%Y%m%d"
        )

        return await SAPApiClient.get_inventory_series(
            config=config,
            object_code="67",
            date_f=today,
            date_t=today
        )

    @staticmethod
    async def get_itr_numbers(
        conn,
        tenant_schema: str,
        search: str = "",
        status: str = "",
        page: int = 1,
        per_page: int = 20
    ):

        conditions = [
            "sap_docentry IS NOT NULL",
            "status = 'Open'"
        ]

        values = []

        # -------------------------
        # SEARCH FILTER
        # -------------------------
        if search:

            conditions.append(f"""
            (
                itr_id ILIKE ${len(values)+1}
                OR sap_docentry ILIKE ${len(values)+1}
                OR sap_docnum ILIKE ${len(values)+1}
                OR remarks ILIKE ${len(values)+1}
                OR driver_name ILIKE ${len(values)+1}
                OR purpose ILIKE ${len(values)+1}
                OR sap_status ILIKE ${len(values)+1}
                OR status ILIKE ${len(values)+1}

                OR EXISTS
                (
                    SELECT 1
                    FROM "{tenant_schema}".ik_itr_item_line l
                    WHERE l.itr_id =
                        "{tenant_schema}".ik_itr_header.itr_id
                    AND
                    (
                        l.item_code ILIKE ${len(values)+1}
                        OR l.item_name ILIKE ${len(values)+1}
                    )
                )
            )
            """)

            values.append(f"%{search}%")

        where_clause = " AND ".join(
            conditions
        )

        # -------------------------
        # COUNT
        # -------------------------
        total_records = await conn.fetchval(
            f"""
            SELECT COUNT(*)
            FROM "{tenant_schema}".ik_itr_header
            WHERE {where_clause}
            """,
            *values
        )

        total_pages = (
            (total_records + per_page - 1)
            // per_page
        )

        offset = (
            (page - 1)
            * per_page
        )

        # -------------------------
        # DATA
        # -------------------------
        rows = await conn.fetch(
            f"""
            SELECT

                itr_id,
                series_id,

                itr_date,
                due_date,
                doc_date,

                branch,
                branch_id,

                customer_code,
                customer_name,

                from_wh_code,
                to_wh_code,

                remarks,
                journal_remarks,

                driver_name,
                oil,
                kilometer,
                purpose,

                sap_docentry,
                sap_docnum,

                sap_status,
                status,

                created_at,
                updated_at,

                created_by,
                updated_by

            FROM "{tenant_schema}".ik_itr_header

            WHERE {where_clause}

            ORDER BY created_at DESC

            LIMIT ${len(values)+1}
            OFFSET ${len(values)+2}
            """,
            *values,
            per_page,
            offset
        )

        return {
            "status": "success",
            "message": "ITR records fetched successfully",
            "meta": {
                "page": page,
                "per_page": per_page,
                "total_records": total_records,
                "total_pages": total_pages
            },
            "count": len(rows),
            "data": [
                dict(row)
                for row in rows
            ]
        }

    @staticmethod
    async def get_itr_details(
        conn,
        tenant_schema: str,
        itr_id: str
    ):

        header = await conn.fetchrow(f'''
            SELECT *
            FROM "{tenant_schema}".ik_itr_header
            WHERE itr_id = $1
        ''', itr_id)

        if not header:
            raise HTTPException(
                status_code=404,
                detail="ITR not found"
            )

        lines = await conn.fetch(f'''
            SELECT *
            FROM "{tenant_schema}".ik_itr_item_line
            WHERE itr_id = $1
            ORDER BY itr_item_line_id
        ''', itr_id)

        header_data = dict(header)

        header_data["created_date"] = (
            header_data["created_at"].strftime("%Y-%m-%d")
            if header_data.get("created_at")
            else None
        )

        header_data["updated_date"] = (
            header_data["updated_at"].strftime("%Y-%m-%d")
            if header_data.get("updated_at")
            else None
        )

        line_data = []

        for line in lines:

            serials = await conn.fetch(f'''
                SELECT
                    itr_serial_line_id,
                    itr_id,
                    itr_item_line_id,
                    serial_no,
                    mnf_serial_no,
                    qty,
                    created_at,
                    created_by,
                    updated_at,
                    updated_by,
                    schema_id
                FROM "{tenant_schema}".ik_itr_serial_line
                WHERE itr_item_line_id = $1
                ORDER BY itr_serial_line_id
            ''', line["itr_item_line_id"])

            row = dict(line)

            row["created_date"] = (
                row["created_at"].strftime("%Y-%m-%d")
                if row.get("created_at")
                else None
            )

            row["updated_date"] = (
                row["updated_at"].strftime("%Y-%m-%d")
                if row.get("updated_at")
                else None
            )

            row["serial_numbers"] = []

            for serial in serials:
                
                

                serial_data = dict(serial)

                serial_data["created_date"] = (
                    serial_data["created_at"].strftime("%Y-%m-%d")
                    if serial_data.get("created_at")
                    else None
                )

                serial_data["updated_date"] = (
                    serial_data["updated_at"].strftime("%Y-%m-%d")
                    if serial_data.get("updated_at")
                    else None
                )

                row["serial_numbers"].append(
                    serial_data
                )

                print("SERIAL ROW =", dict(serial))

            line_data.append(row)

        return {
            "header": header_data,
            "lines": line_data
        }
        @staticmethod
        async def get_bin_details(
            conn,
            item_code: str,
            whs_code: str
        ):

            query = f"""
                SELECT
                    bin_id,
                    bin_code,
                    warehouse_code,
                    is_active
                FROM ik_bin
                WHERE
                    warehouse_code = $1
                    AND is_active = TRUE
                ORDER BY bin_code
            """

            return await conn.fetch(
                query,
                whs_code
            )


    @staticmethod
    async def get_branch_by_warehouse(
        conn,
        tenant_schema: str,
        warehouse_code: str
    ):
        return await conn.fetchrow(
            f"""
            SELECT
                w.warehouse_code,
                w.warehouse_name,
                w.branch_id,
                b.branch_name
            FROM "{tenant_schema}".ik_warehouse w
            LEFT JOIN "{tenant_schema}".ik_branch b
                ON b.branch_id = w.branch_id
            WHERE w.warehouse_code = $1
            """,
            warehouse_code
        )

    @staticmethod
    async def get_recent_stock_transfers(
        request,
        db_pool,
        current_user,
        search: str = "",
        status: str = "",
        from_date: str = None,
        to_date: str = None,
        page: int = 1,
        per_page: int = 20
    ):

        tenant_schema = getattr(
            request.state,
            "schema"
        )

        user_id = str(
            current_user.get("user_id")
        )

        async with db_pool.acquire() as conn:

            conditions = [
                "created_by = $1"
            ]

            values = [user_id]

            # -------------------------
            # STATUS FILTER
            # -------------------------
            if status:
                conditions.append(
                    f"status = ${len(values)+1}"
                )
                values.append(status)

            # -------------------------
            # DATE FILTER
            # -------------------------
            if from_date:
                conditions.append(
                    f"it_date >= ${len(values)+1}"
                )
                values.append(from_date)

            if to_date:
                conditions.append(
                    f"it_date <= ${len(values)+1}"
                )
                values.append(to_date)

            # -------------------------
            # SEARCH FILTER
            # -------------------------
            if search:

                conditions.append(f"""
                (
                    it_id ILIKE ${len(values)+1}
                    OR from_wh_code ILIKE ${len(values)+1}
                    OR to_wh_code ILIKE ${len(values)+1}
                    OR sap_docentry ILIKE ${len(values)+1}
                    OR remarks ILIKE ${len(values)+1}
                    OR driver_name ILIKE ${len(values)+1}
                    OR purpose ILIKE ${len(values)+1}
                    OR sap_status ILIKE ${len(values)+1}
                    OR status ILIKE ${len(values)+1}

                    OR EXISTS
                    (
                        SELECT 1
                        FROM "{tenant_schema}".ik_it_item_line l
                        WHERE l.it_id = "{tenant_schema}".ik_it_header.it_id
                        AND
                        (
                            l.item_code ILIKE ${len(values)+1}
                            OR l.item_name ILIKE ${len(values)+1}
                        )
                    )

                    OR EXISTS
                    (
                        SELECT 1
                        FROM "{tenant_schema}".ik_it_serial_line s
                        WHERE s.it_id = "{tenant_schema}".ik_it_header.it_id
                        AND s.internal_serial_number ILIKE ${len(values)+1}
                    )

                    OR EXISTS
                    (
                        SELECT 1
                        FROM "{tenant_schema}".ik_it_batch_line b
                        WHERE b.it_id = "{tenant_schema}".ik_it_header.it_id
                        AND b.batch_number ILIKE ${len(values)+1}
                    )
                )
                """)

                values.append(f"%{search}%")

            where_clause = " AND ".join(
                conditions
            )

            # -------------------------
            # TOTAL COUNT
            # -------------------------
            count_query = f"""
                SELECT COUNT(*)
                FROM "{tenant_schema}".ik_it_header
                WHERE {where_clause}
            """

            total_records = await conn.fetchval(
                count_query,
                *values
            )

            total_pages = (
                (total_records + per_page - 1)
                // per_page
            )

            offset = (
                (page - 1)
                * per_page
            )

            # -------------------------
            # DATA QUERY
            # -------------------------
            query = f"""
                SELECT

                    it_id,
                    series_id,

                    it_date,
                    due_date,
                    doc_date,

                    branch,
                    branch_id,

                    customer_code,
                    customer_name,

                    from_wh_code,
                    to_wh_code,

                    remarks,
                    journal_remarks,

                    driver_name,
                    oil,
                    kilometer,
                    purpose,

                    sap_docentry,

                    sap_status,
                    status,

                    created_at,
                    updated_at,

                    created_by,
                    updated_by

                FROM
                "{tenant_schema}".ik_it_header

                WHERE {where_clause}

                ORDER BY created_at DESC

                LIMIT ${len(values)+1}
                OFFSET ${len(values)+2}
            """

            rows = await conn.fetch(
                query,
                *values,
                per_page,
                offset
            )

            return {
                "status": "success",
                "message": "Stock transfers fetched successfully",
                "meta": {
                    "page": page,
                    "per_page": per_page,
                    "total_records": total_records,
                    "total_pages": total_pages
                },
                "count": len(rows),
                "data": [
                    dict(row)
                    for row in rows
                ]
            }

    @staticmethod
    async def get_stock_transfer_details(
        conn,
        tenant_schema: str,
        it_id: str
    ):

        header = await conn.fetchrow(
            f"""
            SELECT *
            FROM "{tenant_schema}".ik_it_header
            WHERE it_id = $1
            """,
            it_id
        )

        if not header:
            raise HTTPException(
                status_code=404,
                detail="Stock Transfer not found"
            )

        header_data = dict(header)

        header_data["created_date"] = (
            header_data["created_at"].strftime("%Y-%m-%d")
            if header_data.get("created_at")
            else None
        )

        header_data["updated_date"] = (
            header_data["updated_at"].strftime("%Y-%m-%d")
            if header_data.get("updated_at")
            else None
        )

        lines = await conn.fetch(
            f"""
            SELECT *
            FROM "{tenant_schema}".ik_it_item_line
            WHERE it_id = $1
            ORDER BY it_item_line_id
            """,
            it_id
        )

        line_data = []

        for line in lines:

            row = dict(line)

            row["created_date"] = (
                row["created_at"].strftime("%Y-%m-%d")
                if row.get("created_at")
                else None
            )

            row["updated_date"] = (
                row["updated_at"].strftime("%Y-%m-%d")
                if row.get("updated_at")
                else None
            )

            # ==========================
            # SERIALS
            # ==========================
            serials = await conn.fetch(
                f"""
                SELECT
                    it_serial_line_id,
                    internal_serial_number,
                    quantity,
                    from_wh_code,
                    to_wh_code,
                    created_at
                FROM "{tenant_schema}".ik_it_serial_line
                WHERE it_item_line_id = $1
                ORDER BY it_serial_line_id
                """,
                line["it_item_line_id"]
            )

            row["serial_numbers"] = [
                dict(serial)
                for serial in serials
            ]

            # ==========================
            # BATCHES
            # ==========================
            batches = await conn.fetch(
                f"""
                SELECT
                    it_batch_line_id,
                    batch_number,
                    quantity,
                    from_wh_code,
                    to_wh_code,
                    created_at
                FROM "{tenant_schema}".ik_it_batch_line
                WHERE it_item_line_id = $1
                ORDER BY it_batch_line_id
                """,
                line["it_item_line_id"]
            )

            row["batch_numbers"] = [
                dict(batch)
                for batch in batches
            ]

            line_data.append(row)

        return {
            "status": "success",
            "header": header_data,
            "lines": line_data
        }

    @staticmethod
    async def get_default_bin_details(
        conn,
        tenant_schema: str,
        whs_code: str
    ):

        config = await get_sap_config_by_schema(
            conn,
            tenant_schema
        )

        return await SAPApiClient.get_default_bin_details(
            config,
            whs_code
        )


    @staticmethod
    async def get_bin_details_non_managed(
        conn,
        tenant_schema: str,
        item_code: str,
        whs_code: str
    ):

        config = await get_sap_config_by_schema(
            conn,
            tenant_schema
        )

        return await SAPApiClient.get_bin_details_non_managed(
            config,
            item_code,
            whs_code
        )

    # =====================================
    # STOCK TRANSFER DELIVERY CHALLAN
    # =====================================
    @staticmethod
    async def get_stock_transfer_delivery_challan(
        conn,
        tenant_schema: str,
        doc_entry: int
    ):

        config = await get_sap_config_by_schema(
            conn,
            tenant_schema
        )

        return await SAPApiClient.get_stock_transfer_delivery_challan(
            config=config,
            doc_entry=doc_entry
        )


    # =====================================
    # INVENTORY TRANSFER REQUEST DELIVERY CHALLAN
    # =====================================
    @staticmethod
    async def get_itr_delivery_challan(
        conn,
        tenant_schema: str,
        doc_entry: int
    ):

        config = await get_sap_config_by_schema(
            conn,
            tenant_schema
        )

        return await SAPApiClient.get_itr_delivery_challan(
            config=config,
            doc_entry=doc_entry
        )

    @staticmethod
    async def get_itr_allocated_serial(
        conn,
        tenant_schema,
        item_code,
        whs_code,
        serial_no
    ):

        config = await get_sap_config_by_schema(
            conn,
            tenant_schema
        )

        results = []

        for serial in serial_no:

            data = await SAPApiClient.get_itr_allocated_serial(
                config=config,
                item_code=item_code,
                whs_code=whs_code,
                itr_serial_no=serial
            )

            if isinstance(data, list):
                results.extend(data)

            elif isinstance(data, dict):
                results.extend(data.get("value", []))

        return results

    @staticmethod
    async def get_itr_history(
        conn,
        tenant_schema: str,
        search: str = "",
        status: str = "",
        page: int = 1,
        per_page: int = 20
    ):

        conditions = [
            "sap_docentry IS NOT NULL"
        ]

        values = []

        # -------------------------
        # STATUS FILTER (Optional)
        # -------------------------
        if status:
            conditions.append(
                f"status = ${len(values)+1}"
            )
            values.append(status)

        # -------------------------
        # SEARCH FILTER
        # -------------------------
        if search:

            conditions.append(f"""
            (
                itr_id ILIKE ${len(values)+1}
                OR sap_docentry ILIKE ${len(values)+1}
                OR sap_docnum ILIKE ${len(values)+1}
                OR remarks ILIKE ${len(values)+1}
                OR driver_name ILIKE ${len(values)+1}
                OR purpose ILIKE ${len(values)+1}
                OR sap_status ILIKE ${len(values)+1}
                OR status ILIKE ${len(values)+1}

                OR EXISTS
                (
                    SELECT 1
                    FROM "{tenant_schema}".ik_itr_item_line l
                    WHERE l.itr_id = "{tenant_schema}".ik_itr_header.itr_id
                    AND
                    (
                        l.item_code ILIKE ${len(values)+1}
                        OR l.item_name ILIKE ${len(values)+1}
                    )
                )
            )
            """)

            values.append(f"%{search}%")

        where_clause = " AND ".join(conditions)

        # -------------------------
        # COUNT
        # -------------------------
        total_records = await conn.fetchval(
            f"""
            SELECT COUNT(*)
            FROM "{tenant_schema}".ik_itr_header
            WHERE {where_clause}
            """,
            *values
        )

        total_pages = (
            (total_records + per_page - 1)
            // per_page
        )

        offset = (
            (page - 1)
            * per_page
        )

        # -------------------------
        # DATA
        # -------------------------
        rows = await conn.fetch(
            f"""
            SELECT
                itr_id,
                series_id,
                itr_date,
                due_date,
                doc_date,
                branch,
                branch_id,
                customer_code,
                customer_name,
                from_wh_code,
                to_wh_code,
                remarks,
                journal_remarks,
                driver_name,
                oil,
                kilometer,
                purpose,
                sap_docentry,
                sap_docnum,
                sap_status,
                status,
                created_at,
                updated_at,
                created_by,
                updated_by
            FROM "{tenant_schema}".ik_itr_header
            WHERE {where_clause}
            ORDER BY created_at DESC
            LIMIT ${len(values)+1}
            OFFSET ${len(values)+2}
            """,
            *values,
            per_page,
            offset
        )

        return {
            "status": "success",
            "message": "ITR history fetched successfully",
            "meta": {
                "page": page,
                "per_page": per_page,
                "total_records": total_records,
                "total_pages": total_pages
            },
            "count": len(rows),
            "data": [
                dict(row)
                for row in rows
            ]
        }

    @staticmethod
    async def get_stock_transfer_success(
        request,
        db_pool,
        current_user,
        page: int = 1,
        per_page: int = 20
    ):
        tenant_schema = getattr(request.state, "schema")
        user_id = str(current_user.get("user_id"))

        async with db_pool.acquire() as conn:

            query = f"""
            SELECT
                h.it_id,
                h.it_date,
                h.from_wh_code,
                h.to_wh_code,
                h.branch,
                h.sap_docentry,
                h.sap_docnum,
                h.sap_status,
                h.status,
                h.created_by,
                h.created_at,

                s.success_id,
                s.executed_at,
                s.success_desc,
                s.json AS sap_response

            FROM "{tenant_schema}".ik_it_header h

            LEFT JOIN "{tenant_schema}".ik_success s
                ON s.success_desc ILIKE '%' || h.it_id || '%'
                AND s.type = 'StockTransfer'

            WHERE
                h.created_by = $1
                AND h.sap_status = 'Posted'

            ORDER BY h.created_at DESC
            LIMIT $2
            OFFSET $3
            """

            rows = await conn.fetch(
                query,
                user_id,
                per_page,
                (page - 1) * per_page
            )

            return {
                "status": "success",
                "count": len(rows),
                "data": [dict(r) for r in rows]
            }

    @staticmethod
    async def get_stock_transfer_success(
        request,
        db_pool,
        current_user,
        page: int = 1,
        per_page: int = 20
    ):
        tenant_schema = getattr(request.state, "schema")
        user_id = str(current_user.get("user_id"))

        async with db_pool.acquire() as conn:

            total_records = await conn.fetchval(f"""
                SELECT COUNT(*)
                FROM "{tenant_schema}".ik_it_header
                WHERE created_by = $1
                AND sap_status = 'Posted'
            """, user_id)

            total_pages = (
                (total_records + per_page - 1) // per_page
                if total_records else 1
            )

            query = f"""
            SELECT
                h.it_id,
                h.it_date,
                h.from_wh_code,
                h.to_wh_code,
                h.branch,
                h.sap_docentry,
                h.sap_docnum,
                h.sap_status,
                h.status,
                h.created_by,
                h.created_at,

                s.success_id,
                s.executed_at,
                s.success_desc,
                s.json AS sap_response

            FROM "{tenant_schema}".ik_it_header h

            LEFT JOIN "{tenant_schema}".ik_success s
                ON s.success_desc ILIKE '%' || h.it_id || '%'
                AND s.type = 'StockTransfer'

            WHERE
                h.created_by = $1
                AND h.sap_status = 'Posted'

            ORDER BY h.created_at DESC
            LIMIT $2
            OFFSET $3
            """

            rows = await conn.fetch(
                query,
                user_id,
                per_page,
                (page - 1) * per_page
            )

            return {
                "status": "success",
                "meta": {
                    "page": page,
                    "per_page": per_page,
                    "total_records": total_records,
                    "total_pages": total_pages
                },
                "count": len(rows),
                "data": [dict(row) for row in rows]
            }

    @staticmethod
    async def get_stock_transfer_failed(
        request,
        db_pool,
        current_user,
        page: int = 1,
        per_page: int = 20
    ):
        tenant_schema = getattr(request.state, "schema")
        user_id = str(current_user.get("user_id"))

        async with db_pool.acquire() as conn:

            total_records = await conn.fetchval(f"""
                SELECT COUNT(*)
                FROM "{tenant_schema}".ik_it_header
                WHERE created_by = $1
                AND sap_status = 'Failed'
            """, user_id)

            total_pages = (
                (total_records + per_page - 1) // per_page
                if total_records else 1
            )

            query = f"""
            SELECT
                h.it_id,
                h.it_date,
                h.from_wh_code,
                h.to_wh_code,
                h.branch,
                h.sap_docentry,
                h.sap_docnum,
                h.sap_status,
                h.status,
                h.created_by,
                h.created_at,

                e.error_id,
                e.executed_at,
                e.error_desc,
                e.json AS error_response

            FROM "{tenant_schema}".ik_it_header h

            LEFT JOIN LATERAL
            (
                SELECT
                    error_id,
                    executed_at,
                    error_desc,
                    json
                FROM "{tenant_schema}".ik_error e
                WHERE
                    e.type = 'StockTransfer'
                    AND e.created_by = $1
                    AND e.created_by = h.created_by
                    AND e.executed_at >= h.created_at
                    AND e.executed_at <= h.created_at + INTERVAL '5 seconds'
                ORDER BY e.executed_at ASC
                LIMIT 1
            ) e ON TRUE

            WHERE
                h.created_by = $1
                AND h.sap_status = 'Failed'

            ORDER BY h.created_at DESC
            LIMIT $2
            OFFSET $3
            """

            rows = await conn.fetch(
                query,
                user_id,
                per_page,
                (page - 1) * per_page
            )

            return {
                "status": "success",
                "meta": {
                    "page": page,
                    "per_page": per_page,
                    "total_records": total_records,
                    "total_pages": total_pages
                },
                "count": len(rows),
                "data": [dict(row) for row in rows]
            }

    @staticmethod
    async def get_itr_success(
        request,
        db_pool,
        current_user,
        page: int = 1,
        per_page: int = 20
    ):
        tenant_schema = getattr(request.state, "schema")
        user_id = str(current_user.get("user_id"))

        async with db_pool.acquire() as conn:

            total_records = await conn.fetchval(f"""
                SELECT COUNT(*)
                FROM "{tenant_schema}".ik_itr_header
                WHERE created_by = $1
                AND sap_status = 'Posted'
            """, user_id)

            total_pages = (
                (total_records + per_page - 1) // per_page
                if total_records else 1
            )

            query = f"""
            SELECT
                h.itr_id,
                h.itr_date,
                h.from_wh_code,
                h.to_wh_code,
                h.branch,
                h.sap_docentry,
                h.sap_docnum,
                h.sap_status,
                h.status,
                h.created_by,
                h.created_at,

                s.success_id,
                s.executed_at,
                s.success_desc,
                s.json AS sap_response

            FROM "{tenant_schema}".ik_itr_header h

            LEFT JOIN "{tenant_schema}".ik_success s
                ON s.success_desc ILIKE '%' || h.itr_id || '%'
                AND s.type = 'InventoryTransferRequest'

            WHERE
                h.created_by = $1
                AND h.sap_status = 'Posted'

            ORDER BY h.created_at DESC

            LIMIT $2
            OFFSET $3
            """

            rows = await conn.fetch(
                query,
                user_id,
                per_page,
                (page - 1) * per_page
            )

            return {
                "status": "success",
                "meta": {
                    "page": page,
                    "per_page": per_page,
                    "total_records": total_records,
                    "total_pages": total_pages
                },
                "count": len(rows),
                "data": [dict(row) for row in rows]
            }

    @staticmethod
    async def get_itr_failed(
        request,
        db_pool,
        current_user,
        page: int = 1,
        per_page: int = 20
    ):
        tenant_schema = getattr(request.state, "schema")
        user_id = str(current_user.get("user_id"))

        async with db_pool.acquire() as conn:

            total_records = await conn.fetchval(f"""
                SELECT COUNT(*)
                FROM "{tenant_schema}".ik_itr_header
                WHERE created_by = $1
                AND sap_status = 'Failed'
            """, user_id)

            total_pages = (
                (total_records + per_page - 1) // per_page
                if total_records else 1
            )

            query = f"""
            SELECT
                h.itr_id,
                h.itr_date,
                h.from_wh_code,
                h.to_wh_code,
                h.branch,
                h.sap_docentry,
                h.sap_docnum,
                h.sap_status,
                h.status,
                h.created_by,
                h.created_at,

                e.error_id,
                e.executed_at,
                e.error_desc,
                e.json AS error_response

            FROM "{tenant_schema}".ik_itr_header h

            LEFT JOIN LATERAL
            (
                SELECT
                    error_id,
                    executed_at,
                    error_desc,
                    json
                FROM "{tenant_schema}".ik_error e
                WHERE
                    e.type = 'InventoryTransferRequest'
                    AND e.created_by = $1
                    AND e.created_by = h.created_by
                    AND e.executed_at >= h.created_at
                    AND e.executed_at <= h.created_at + INTERVAL '5 seconds'
                ORDER BY e.executed_at ASC
                LIMIT 1
            ) e ON TRUE

            WHERE
                h.created_by = $1
                AND h.sap_status = 'Failed'

            ORDER BY h.created_at DESC

            LIMIT $2
            OFFSET $3
            """

            rows = await conn.fetch(
                query,
                user_id,
                per_page,
                (page - 1) * per_page
            )

            return {
                "status": "success",
                "meta": {
                    "page": page,
                    "per_page": per_page,
                    "total_records": total_records,
                    "total_pages": total_pages
                },
                "count": len(rows),
                "data": [dict(row) for row in rows]
            }