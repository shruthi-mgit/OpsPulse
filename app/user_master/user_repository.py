import asyncpg
import json

def safe_json_loads(val, default=None):
    if default is None:
        default = []
    if val is None:
        return default
    if isinstance(val, (list, dict)):
        return val
    if isinstance(val, str):
        val_str = val.strip()
        if not val_str:
            return default
        if (val_str.startswith("[") and val_str.endswith("]")) or (val_str.startswith("{") and val_str.endswith("}")):
            try:
                return json.loads(val_str)
            except Exception:
                return default
        return [val_str]
    return default

# ======================================================
# TENANT USER REPOSITORY
# ======================================================

class TenantUserRepository:

    @staticmethod
    async def get_creator(conn, email):

        return await conn.fetchrow(
            """
            SELECT user_id
            FROM ik_opspulse_b1.ik_global_users
            WHERE email=$1
            """,
            email,
        )

    @staticmethod
    async def get_users_by_schema(conn, schema_id):

        rows = await conn.fetch(
            f"""
            SELECT
                user_id,
                first_name,
                last_name,
                email,
                role,
                module_ids,
                mobile_number,
                branch,
                branch_id,
                warehouse,
                warehouse_code,
                item_group,
                item_group_code,
                is_active,
                created_at
            FROM "{schema_id}".ik_users
            ORDER BY created_at DESC
            """
        )

        users = []

        for row in rows:

            user = dict(row)

            user["module_ids"] = safe_json_loads(user.get("module_ids"))
            user["branch"] = safe_json_loads(user.get("branch"))
            user["branch_id"] = safe_json_loads(user.get("branch_id"))
            user["warehouse"] = safe_json_loads(user.get("warehouse"))
            user["warehouse_code"] = safe_json_loads(user.get("warehouse_code"))
            user["item_group"] = safe_json_loads(user.get("item_group"))
            user["item_group_code"] = safe_json_loads(user.get("item_group_code"))

            users.append(user)

        return users
    @staticmethod
    async def check_email_exists(conn, email):

        return await conn.fetchrow(
            """
            SELECT 1
            FROM ik_opspulse_b1.ik_global_users
            WHERE email=$1
            """,
            email,
        )
    @staticmethod
    async def get_user(conn, tenant_schema, user_id):

        return await conn.fetchrow(
            f'''
            SELECT user_id
            FROM "{tenant_schema}".ik_users
            WHERE user_id = $1
            ''',
            user_id
        )

    # =========================
    # VALIDATE BRANCH
    # =========================
    @staticmethod
    async def validate_branch(conn, tenant_schema, branch_id):

        return await conn.fetchrow(
            f'''
            SELECT branch_id
            FROM "{tenant_schema}".ik_branch
            WHERE branch_id = $1
            ''',
            branch_id
        )

    # =========================
    # VALIDATE WAREHOUSE
    # =========================
    @staticmethod
    async def validate_warehouse(conn, tenant_schema, warehouse_code):

        return await conn.fetchrow(
            f'''
            SELECT warehouse_code
            FROM "{tenant_schema}".ik_warehouse
            WHERE warehouse_code = $1
            ''',
            warehouse_code
        )

    # =========================
    # VALIDATE ITEM GROUP
    # =========================
    @staticmethod
    async def validate_item_group(conn, tenant_schema, item_group_code):

        return await conn.fetchrow(
            f'''
            SELECT item_group_code
            FROM "{tenant_schema}".ik_item_group
            WHERE item_group_code = $1
            ''',
            item_group_code
        )

    # =========================
    # UPDATE TENANT USER
    # =========================
    @staticmethod
    async def update_tenant_user(conn, tenant_schema, user_id, data_dict):

        update_fields = []
        values = []
        index = 1

        for key, value in data_dict.items():

            if key == "module_names":
                continue

            if key in ["module_ids", "branch", "branch_id", "warehouse", "warehouse_code", "item_group", "item_group_code"]:

                value = json.dumps(value)
                update_fields.append(f"{key} = ${index}::jsonb")

            else:

                update_fields.append(f"{key} = ${index}")

            values.append(value)
            index += 1

        if not update_fields:
            return

        values.append(user_id)

        query = f"""
            UPDATE "{tenant_schema}".ik_users
            SET {", ".join(update_fields)},
                updated_at = NOW()
            WHERE user_id = ${index}
        """

        print(query)
        print(values)

        await conn.execute(query, *values)
    # =========================
    # UPDATE GLOBAL USER
    # =========================
    @staticmethod
    async def update_global_user(conn, user_id, data_dict):

        allowed_fields = ["first_name", "last_name", "email", "mobile_number", "role", "is_active"]

        update_fields = []
        values = []
        index = 1

        for key in allowed_fields:
            if key in data_dict:
                update_fields.append(f"{key}=${index}")
                values.append(data_dict[key])
                index += 1

        if not update_fields:
            return

        values.append(user_id)

        query = f"""
            UPDATE ik_opspulse_b1.ik_global_users
            SET {", ".join(update_fields)},
                updated_at = NOW()
            WHERE user_id = ${index}
        """

        await conn.execute(query, *values)

    @staticmethod
    async def get_user(conn, tenant_schema, user_id):

        return await conn.fetchrow(
            f'''
            SELECT user_id
            FROM "{tenant_schema}".ik_users
            WHERE user_id = $1
            ''',
            user_id
        )

    # =========================
    # UPDATE ACTIVE STATUS (TENANT)
    # =========================
    @staticmethod
    async def update_user_active_status(conn, tenant_schema, user_id, is_active):

        await conn.execute(
            f'''
            UPDATE "{tenant_schema}".ik_users
            SET is_active = $1,
                updated_at = NOW()
            WHERE user_id = $2
            ''',
            is_active,
            user_id
        )

    # =========================
    # UPDATE ACTIVE STATUS (GLOBAL)
    # =========================
    @staticmethod
    async def update_global_user_status(conn, user_id, is_active):

        await conn.execute(
            """
            UPDATE ik_opspulse_b1.ik_global_users
            SET is_active = $1,
                updated_at = NOW()
            WHERE user_id = $2
            """,
            is_active,
            user_id
        )

    @staticmethod
    async def get_modules(conn):

        return await conn.fetch(
            """
            SELECT
                global_module_id,
                global_module_name
            FROM ik_opspulse_b1.ik_global_modules
            ORDER BY global_module_name
            """
        )
    
# ======================================================
# GLOBAL USER REPOSITORY
# ======================================================

class UserRepository:

    # -----------------------------
    # LOGIN LOOKUP
    # -----------------------------
    @staticmethod
    async def get_global_user_by_email(conn: asyncpg.Connection, email: str):

        return await conn.fetchrow(
            """
            SELECT global_user_id,
                   user_id,
                   first_name,
                   password,
                   role,
                   schema_id,
                   is_password_changed,
                   is_active
            FROM ik_opspulse_b1.ik_global_users
            WHERE LOWER(email) = LOWER($1) AND is_active=TRUE
            """,
            email,
        )

    # -----------------------------
    # GET GLOBAL USER BY ID
    # -----------------------------
    @staticmethod
    async def get_global_user(conn, user_id: str):

        return await conn.fetchrow(
            """
            SELECT user_id, schema_id
            FROM ik_opspulse_b1.ik_global_users
            WHERE user_id=$1
            """,
            user_id,
        )

    # -----------------------------
    # TENANT USER CHECK
    # -----------------------------
    @staticmethod
    async def get_tenant_user(conn, schema_id, user_id):

        row = await conn.fetchrow(
            f"""
            SELECT
                user_id,
                role,
                is_active,
                module_ids,
                branch,
                branch_id,
                warehouse,
                warehouse_code,
                item_group,
                item_group_code
            FROM "{schema_id}".ik_users
            WHERE user_id = $1
            AND is_active = TRUE
            """,
            user_id,
        )

        if not row:
            return None

        user = dict(row)

        # Admin does not have restricted modules/branches/warehouses/item_groups assigned
        if user.get("role") == "Admin":
            user["module_ids"] = None
            user["branch"] = None
            user["branch_id"] = None
            user["warehouse"] = None
            user["warehouse_code"] = None
            user["item_group"] = None
            user["item_group_code"] = None
        else:
            # Convert JSONB values safely for regular users
            user["module_ids"] = safe_json_loads(user.get("module_ids"))
            user["branch"] = safe_json_loads(user.get("branch"))
            user["branch_id"] = safe_json_loads(user.get("branch_id"))
            user["warehouse"] = safe_json_loads(user.get("warehouse"))
            user["warehouse_code"] = safe_json_loads(user.get("warehouse_code"))
            user["item_group"] = safe_json_loads(user.get("item_group"))
            user["item_group_code"] = safe_json_loads(user.get("item_group_code"))

        return user

    # -----------------------------
    # GET TENANT PASSWORD
    # -----------------------------
    @staticmethod
    async def get_tenant_user_password(conn, schema_id, user_id):

        return await conn.fetchrow(
            f"""
            SELECT password
            FROM "{schema_id}".ik_users
            WHERE user_id=$1 AND is_active=TRUE
            """,
            user_id,
        )

    # -----------------------------
    # UPDATE TENANT PASSWORD
    # -----------------------------
    @staticmethod
    async def update_tenant_password(
        conn,
        schema_id,
        user_id,
        password,
    ):

        await conn.execute(
            f"""
            UPDATE "{schema_id}".ik_users
            SET password=$1,
                is_password_changed=TRUE
            WHERE user_id=$2
            """,
            password,
            user_id,
        )

    # -----------------------------
    # UPDATE GLOBAL PASSWORD
    # -----------------------------
    @staticmethod
    async def update_global_password(conn, user_id, password):

        await conn.execute(
            """
            UPDATE ik_opspulse_b1.ik_global_users
            SET password=$1,
                is_password_changed=TRUE
            WHERE user_id=$2
            """,
            password,
            user_id,
        )

    # -----------------------------
    # STORE RESET OTP
    # -----------------------------
    @staticmethod
    async def store_reset_otp(conn, email, otp, expiry):

        await conn.execute(
            """
            UPDATE ik_opspulse_b1.ik_global_users
            SET token=$1
            WHERE email=$2
            """,
            otp,
            email,
        )

    # -----------------------------
    # GET USER BY OTP
    # -----------------------------
    @staticmethod
    async def get_user_by_otp(conn, email, otp):

        return await conn.fetchrow(
            """
            SELECT user_id, schema_id
            FROM ik_opspulse_b1.ik_global_users
            WHERE email=$1 AND token=$2
            """,
            email,
            otp,
        )

    # -----------------------------
    # CLEAR OTP
    # -----------------------------
    @staticmethod
    async def clear_reset_otp(conn, user_id):

        await conn.execute(
            """
            UPDATE ik_opspulse_b1.ik_global_users
            SET token=NULL
            WHERE user_id=$1
            """,
            user_id,
        )

    # -----------------------------
    # ADMIN FIND USER
    # -----------------------------
    @staticmethod
    async def get_tenant_user_by_email(conn, schema_id, email):

        return await conn.fetchrow(
            f"""
            SELECT user_id
            FROM "{schema_id}".ik_users
            WHERE email=$1 AND is_active=TRUE
            """,
            email,
        )

    # -----------------------------
    # ADMIN RESET PASSWORD
    # -----------------------------
    @staticmethod
    async def admin_update_tenant_password(
        conn,
        schema_id,
        user_id,
        password,
    ):

        await conn.execute(
            f"""
            UPDATE "{schema_id}".ik_users
            SET password=$1,
                is_password_changed=FALSE
            WHERE user_id=$2
            """,
            password,
            user_id,
        )

    @staticmethod
    async def admin_update_global_password(
        conn,
        user_id,
        password,
    ):

        await conn.execute(
            """
            UPDATE ik_opspulse_b1.ik_global_users
            SET password=$1,
                is_password_changed=FALSE
            WHERE user_id=$2
            """,
            password,
            user_id,
        )

        # -----------------------------
    # INSERT ACCESS LOG
    # -----------------------------
    @staticmethod
    async def insert_access_log(
        conn,
        tenant_schema,
        user_id,
        role,
    ):

        seq = await conn.fetchval(
            f"""SELECT nextval('"{tenant_schema}".ik_accesslog_seq')"""
        )

        log_id = f"ACL{seq:05d}"

        await conn.execute(
            f"""
            INSERT INTO "{tenant_schema}".ik_accesslog
            (
                log_id,
                user_id,
                role,
                login_date,
                login_time
            )
            VALUES
            (
                $1,
                $2,
                $3,
                CURRENT_DATE,
                CURRENT_TIME
            )
            """,
            log_id,
            user_id,
            role,
        )

        return log_id
    

    # -----------------------------
    # UPDATE LOGOUT TIME
    # -----------------------------
    @staticmethod
    async def update_logout_time(
        conn,
        tenant_schema,
        user_id,
    ):

        await conn.execute(
            f"""
            UPDATE "{tenant_schema}".ik_accesslog
            SET
                logout_date = CURRENT_DATE,
                logout_time = CURRENT_TIME
            WHERE log_id = (
                SELECT log_id
                FROM "{tenant_schema}".ik_accesslog
                WHERE user_id = $1
                  AND logout_time IS NULL
                ORDER BY login_date DESC,
                         login_time DESC
                LIMIT 1
            )
            """,
            user_id,
        )