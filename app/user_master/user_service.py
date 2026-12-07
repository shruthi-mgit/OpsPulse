import asyncpg
import random
from datetime import datetime, timedelta
from fastapi import HTTPException
import os

from app.auth.security import PasswordEncoder
from app.auth.jwt_utils import JWTUtility
from app.auth.jwt_service import JWTService
from app.user_master.user_repository import TenantUserRepository
from app.user_master.user_repository import UserRepository
from app.user_master.user_email_service import send_user_onboard_email
from app.user_master.user_email_service import send_reset_otp_email
import json


class UserService:

    # ==================================================
    # LOGIN
    # ==================================================

    @staticmethod
    async def login(payload, db_pool):

        email = payload.email.strip()
        password = payload.password.strip()

        if not email or not password:
            raise HTTPException(400, "Email and password required")

        jwt_service = JWTService(db_pool)

        async with db_pool.acquire() as conn:

            # -----------------------------
            # GLOBAL USER FETCH
            # -----------------------------
            global_user = await UserRepository.get_global_user_by_email(
                conn,
                email
            )

            if not global_user:
                raise HTTPException(401, "Invalid credentials")

            # -----------------------------
            # GLOBAL USER ACTIVE CHECK
            # -----------------------------
            if not global_user.get("is_active", True):
                raise HTTPException(403, "User is inactive. Contact admin.")

            # -----------------------------
            # PASSWORD CHECK
            # -----------------------------
            is_match = PasswordEncoder.matches(
                password,
                global_user["password"]
            )

            if not is_match:
                raise HTTPException(401, "Invalid credentials")

            role = global_user["role"]
            schema_id = global_user["schema_id"]

            # ==========================================================
            # SUPER ADMIN LOGIN (NO COMPANY CHECK)
            # ==========================================================
            if role == "SuperAdmin":

                system_schema = "ik_opspulse_b1"

                token = JWTUtility.generate_token(
                    username=email,
                    user_id=global_user["user_id"],
                    user_name=global_user["first_name"],
                    company_schema=system_schema,
                    roles=[role]
                )

                await jwt_service.store_or_update_jwt(
                    user_id=global_user["user_id"],
                    token=token,
                    role=role,
                    schema=system_schema
                )

                # await UserRepository.insert_access_log(
                #     conn,
                #     schema_id,
                #     global_user["user_id"],
                #     role
                # )

                return {
                    "message": "Login successful",
                    "status": "success",
                    "token": token,
                    "token_type": "Bearer",
                    "role": role,
                    "schema": system_schema,
                    "global_user_id": global_user["global_user_id"],
                    "user_id": global_user["user_id"],
                    "user_name": global_user["first_name"]
                }

            # ==========================================================
            # COMPANY VALIDATION (ONLY FOR TENANT USERS)
            # ==========================================================
            company = await conn.fetchrow("""
                SELECT is_active, is_approved
                FROM ik_opspulse_b1.ik_onboarding_company
                WHERE schema_id = $1
            """, schema_id)

            if not company:
                raise HTTPException(404, "Company not found")

            if not company["is_approved"]:
                raise HTTPException(403, "Company not approved")

            if not company["is_active"]:
                raise HTTPException(403, "Company is inactive. Contact admin")

            # ==========================================================
            # TENANT USER FETCH
            # ==========================================================
            tenant_user = await UserRepository.get_tenant_user(
                conn,
                schema_id,
                global_user["user_id"]
            )
            if not tenant_user:
                raise HTTPException(404, "User not found in tenant")

            module_ids = tenant_user.get("module_ids") or []
            if isinstance(module_ids, str):
                try:
                    module_ids = json.loads(module_ids)
                except Exception:
                    module_ids = []

            # -----------------------------
            # TENANT USER ACTIVE CHECK
            # -----------------------------
            if not tenant_user.get("is_active", True):
                raise HTTPException(403, "User is inactive in tenant")

            branch = tenant_user.get("branch") or []
            branch_id = tenant_user.get("branch_id") or []
            warehouse = tenant_user.get("warehouse") or []
            warehouse_code = tenant_user.get("warehouse_code") or []
            item_group = tenant_user.get("item_group") or []
            item_group_code = tenant_user.get("item_group_code") or []

            # ==========================================================
            # TOKEN GENERATION
            # ==========================================================
            token = JWTUtility.generate_token(
                username=email,
                user_id=global_user["user_id"],
                user_name=global_user["first_name"],
                company_schema=schema_id,
                roles=[role]
            )

            await jwt_service.store_or_update_jwt(
                user_id=global_user["user_id"],
                token=token,
                role=role,
                schema=schema_id
            )

            if role not in ["Admin"]:
                await UserRepository.insert_access_log(
                    conn,
                    schema_id,
                    global_user["user_id"],
                    role
                )

            # ==========================================================
            # FORCE PASSWORD CHANGE
            # ==========================================================
            if not global_user.get("is_password_changed", True):
                return {
                    "message": "Password change required",
                    "status": "success",
                    "force_password_change": True,
                    "token": token,
                    "role": role,
                    "schema": schema_id,
                    "global_user_id": global_user["global_user_id"],
                    "module_ids": module_ids,
                    "branch": branch,
                    "branch_id": branch_id,
                    "warehouse": warehouse,
                    "warehouse_code": warehouse_code,
                    "item_group": item_group,
                    "item_group_code": item_group_code,
                    "user_id": global_user["user_id"],
                    "user_name": global_user["first_name"],
                }

            # ==========================================================
            # SUCCESS RESPONSE
            # ==========================================================
            return {
                "message": "Login successful",
                "status": "success",
                "token": token,
                "token_type": "Bearer",
                "role": role,
                "schema": schema_id,
                "global_user_id": global_user["global_user_id"],
                "module_ids": module_ids,
                "branch": branch,
                "branch_id": branch_id,
                "warehouse": warehouse,
                "warehouse_code": warehouse_code,
                "item_group": item_group,
                "item_group_code": item_group_code,
                "user_id": global_user["user_id"],
                "user_name": global_user["first_name"],
            }
            
                    
    # ==================================================
    # CHANGE PASSWORD
    # ==================================================

    @staticmethod
    async def change_password(request, data, db_pool):

        claims = getattr(request.state, "user", None)

        if not claims:
            raise HTTPException(401, "Unauthorized")

        tenant_schema = claims.get("company_schema")
        user_id = claims.get("userId")

        if not tenant_schema:
            raise HTTPException(400, "Schema missing in token")

        if not user_id:
            raise HTTPException(400, "User id missing in token")

        async with db_pool.acquire() as conn:

            user = await UserRepository.get_tenant_user_password(
                conn,
                tenant_schema,
                user_id
            )

            if not user:
                raise HTTPException(404, "User not found")

            if not PasswordEncoder.matches(
                data.old_password,
                user["password"]
            ):
                raise HTTPException(401, "Old password incorrect")

            new_hashed = PasswordEncoder.hash_password(data.new_password)

            await UserRepository.update_tenant_password(
                conn,
                tenant_schema,
                user_id,
                new_hashed
            )

            await UserRepository.update_global_password(
                conn,
                user_id,
                new_hashed
            )

        return {"message": "Password changed successfully"}

    # ==================================================
    # LOGOUT
    # ==================================================

    @staticmethod
    async def logout(request, db_pool):

        auth_header = request.headers.get("Authorization")

        if not auth_header or not auth_header.startswith("Bearer "):
            raise HTTPException(401, "Unauthorized")

        token = auth_header.split(" ")[1]

        user = getattr(request.state, "user", None)

        if not user:
            raise HTTPException(401, "Unauthorized")

        schema = user.get("company_schema")

        jwt_service = JWTService(db_pool)

        async with db_pool.acquire() as conn:

            await jwt_service.delete_jwt(
                token=token,
                schema=schema
            )

            await UserRepository.update_logout_time(
                conn,
                schema,
                user["userId"]
            )

        return {
            "message": "Logged out successfully"
        }

    # ==================================================
    # FORGOT PASSWORD
    # ==================================================

    @staticmethod
    async def forgot_password(payload, background_tasks, db_pool):

        email = payload.email

        async with db_pool.acquire() as conn:

            user = await conn.fetchrow("""
                SELECT user_id
                FROM ik_opspulse_b1.ik_global_users
                WHERE email=$1 AND is_active=TRUE
            """, email)

            if not user:
                return {"message": "If email exists, OTP sent"}

            otp = str(random.randint(100000, 999999))
            expiry = datetime.utcnow() + timedelta(minutes=10)

            await UserRepository.store_reset_otp(
                conn,
                email,
                otp,
                expiry
            )

            background_tasks.add_task(
                send_reset_otp_email,
                email,
                otp
            )

        return {"message": "If email exists, OTP sent"}

    # ==================================================
    # VERIFY OTP RESET
    # ==================================================

    @staticmethod
    async def verify_otp_reset(payload, db_pool):

        email = payload.email
        otp = payload.otp
        new_password = payload.new_password

        async with db_pool.acquire() as conn:
            async with conn.transaction():

                user = await UserRepository.get_user_by_otp(
                    conn,
                    email,
                    otp
                )

                if not user:
                    raise HTTPException(400, "Invalid OTP")


                hashed = PasswordEncoder.hash_password(new_password)

                await UserRepository.update_global_password(
                    conn,
                    user["user_id"],
                    hashed
                )

                await UserRepository.clear_reset_otp(
                    conn,
                    user["user_id"]
                )

                await conn.execute(f"""
                    UPDATE "{user['schema_id']}".ik_users
                    SET password=$1,
                        is_password_changed=TRUE
                    WHERE user_id=$2
                """, hashed, user["user_id"])

        return {"message": "Password reset successful"}
    
    
    @staticmethod
    async def super_admin_reset_password(
        data,
        request,
        db_pool,
    ):

        role = getattr(request.state, "role", "ANONYMOUS")

        if role != "SuperAdmin":
            raise HTTPException(
                403,
                "Only Super Admin can reset password",
            )

        user_id = data.user_id
        new_password = data.new_password

        hashed = PasswordEncoder.hash_password(new_password)

        async with db_pool.acquire() as conn:
            async with conn.transaction():

                # -------------------------
                # get user
                # -------------------------
                user = await UserRepository.get_global_user(
                    conn,
                    user_id,
                )

                if not user:
                    raise HTTPException(
                        404,
                        "User not found",
                    )

                schema_id = user["schema_id"]

                # -------------------------
                # update global
                # -------------------------
                await UserRepository.update_global_password(
                    conn,
                    user_id,
                    hashed,
                )

                # -------------------------
                # update tenant
                # -------------------------
                if schema_id:

                    await UserRepository.update_tenant_password(
                        conn,
                        schema_id,
                        user_id,
                        hashed,
                    )

        return {
            "message": "Password reset successfully",
            "user_id": user_id,
        }

    @staticmethod
    async def update_tenant_user(
        user_id,
        payload,
        request,
        db_pool
    ):

        role = getattr(request.state, "role", None)
        token_schema = getattr(request.state, "schema", None)

        if role not in ["Admin", "SuperAdmin"]:
            raise HTTPException(403, "Permission denied")

        # Only include fields actually sent by the client
        data_dict = payload.dict(
            exclude_unset=True,
            exclude_none=True
        )

        # Remove frontend helper fields that do not exist as DB columns
        data_dict.pop("module_names", None)

        if not data_dict:
            raise HTTPException(400, "No fields to update")

        print("DATA_DICT =", data_dict)

        try:
            async with db_pool.acquire() as conn:
                async with conn.transaction():

                    # Look up user in global table to resolve the exact tenant schema
                    global_user = await UserRepository.get_global_user(
                        conn,
                        user_id
                    )

                    if not global_user:
                        raise HTTPException(404, "User not found")

                    tenant_schema = global_user["schema_id"]

                    # Cross-tenant permission check for tenant Admin
                    if role != "SuperAdmin" and tenant_schema != token_schema:
                        raise HTTPException(403, "Cross tenant access denied")

                    # Check user exists in tenant schema
                    user = await TenantUserRepository.get_user(
                        conn,
                        tenant_schema,
                        user_id
                    )

                    if not user:
                        raise HTTPException(404, "User not found in tenant")

                    # Role validation
                    if "role" in data_dict:
                        if data_dict["role"] not in ["Admin", "Finance", "Store"]:
                            raise HTTPException(400, "Invalid role")

                    # Branch validation
                    if "branch_id" in data_dict:

                        if not data_dict["branch_id"]:
                            raise HTTPException(400, "At least one branch is required")

                        if "branch" not in data_dict:
                            raise HTTPException(400, "Branch names are required")

                        if len(data_dict["branch"]) != len(data_dict["branch_id"]):
                            raise HTTPException(
                                400,
                                "branch and branch_id count mismatch"
                            )

                        for branch_id in data_dict["branch_id"]:

                            branch = await TenantUserRepository.validate_branch(
                                conn,
                                tenant_schema,
                                branch_id
                            )

                            if not branch:
                                raise HTTPException(
                                    400,
                                    f"Invalid branch_id: {branch_id}"
                                )

                    # Warehouse validation
                    if "warehouse_code" in data_dict and data_dict["warehouse_code"]:
                        if "warehouse" in data_dict and len(data_dict["warehouse"]) != len(data_dict["warehouse_code"]):
                            raise HTTPException(
                                400,
                                "warehouse and warehouse_code count mismatch"
                            )

                        for whs_code in data_dict["warehouse_code"]:
                            whs = await TenantUserRepository.validate_warehouse(
                                conn,
                                tenant_schema,
                                whs_code
                            )
                            if not whs:
                                raise HTTPException(
                                    400,
                                    f"Invalid warehouse_code: {whs_code}"
                                )

                    # Item group validation
                    if "item_group_code" in data_dict and data_dict["item_group_code"]:
                        if "item_group" in data_dict and len(data_dict["item_group"]) != len(data_dict["item_group_code"]):
                            raise HTTPException(
                                400,
                                "item_group and item_group_code count mismatch"
                            )

                        for ig_code in data_dict["item_group_code"]:
                            ig = await TenantUserRepository.validate_item_group(
                                conn,
                                tenant_schema,
                                ig_code
                            )
                            if not ig:
                                raise HTTPException(
                                    400,
                                    f"Invalid item_group_code: {ig_code}"
                                )

                    # Update tenant user
                    await TenantUserRepository.update_tenant_user(
                        conn,
                        tenant_schema,
                        user_id,
                        data_dict
                    )

                    # Update global user
                    await TenantUserRepository.update_global_user(
                        conn,
                        user_id,
                        data_dict
                    )

            return {
                "status": "success",
                "message": "Tenant user updated successfully"
            }

        except asyncpg.UniqueViolationError as e:

            # Duplicate email
            if "ik_global_users_email_key" in str(e):
                raise HTTPException(
                    status_code=400,
                    detail="Email already exists."
                )

            raise HTTPException(
                status_code=400,
                detail="Duplicate data found."
            )

        except HTTPException:
            raise

        except Exception as e:
            print("Update Tenant User Error:", e)
            raise HTTPException(
                status_code=500,
                detail="Internal Server Error"
            )

    @staticmethod
    async def update_user_active_status(
        user_id,
        is_active,
        request,
        db_pool
    ):

        role = getattr(request.state, "role", None)
        token_schema = getattr(request.state, "schema", None)

        if role not in ["Admin", "SuperAdmin"]:
            raise HTTPException(403, "Permission denied")

        try:
            async with db_pool.acquire() as conn:
                async with conn.transaction():

                    global_user = await UserRepository.get_global_user(
                        conn,
                        user_id
                    )

                    if not global_user:
                        raise HTTPException(404, "User not found")

                    tenant_schema = global_user["schema_id"]

                    if role != "SuperAdmin" and tenant_schema != token_schema:
                        raise HTTPException(403, "Cross tenant access denied")

                    user = await TenantUserRepository.get_user(
                        conn,
                        tenant_schema,
                        user_id
                    )

                    if not user:
                        raise HTTPException(404, "User not found in tenant")

                    await TenantUserRepository.update_user_active_status(
                        conn,
                        tenant_schema,
                        user_id,
                        is_active
                    )

                    await TenantUserRepository.update_global_user_status(
                        conn,
                        user_id,
                        is_active
                    )

            action = "activated" if is_active else "deactivated"
            return {
                "status": "success",
                "message": f"User {action} successfully"
            }

        except HTTPException:
            raise

        except Exception as e:
            print("Update User Active Status Error:", e)
            raise HTTPException(
                status_code=500,
                detail="Internal Server Error"
            )

class TenantUserService:

    @staticmethod
    async def create_tenant_user(
        tenant_schema,
        data,
        request,
        background_tasks,
        db_pool,
    ):

        user_claims = getattr(request.state, "user", {})
        token_email = user_claims.get("sub")
        token_schema = user_claims.get("company_schema")
        role = getattr(request.state, "role", "ANONYMOUS")

        if role not in ["Admin", "SuperAdmin"]:
            raise HTTPException(403, "Permission denied")

        if role != "SuperAdmin" and tenant_schema != token_schema:
            raise HTTPException(403, "Cross-tenant access denied")

        async with db_pool.acquire() as conn:
            async with conn.transaction():

                # -----------------------------
                # creator
                # -----------------------------
                creator = await TenantUserRepository.get_creator(
                    conn,
                    token_email,
                )

                if not creator:
                    raise HTTPException(401, "Invalid user")

                created_by = creator["user_id"]
                updated_by = created_by
                # -----------------------------
                # duplicate check
                # -----------------------------
                exists = await TenantUserRepository.check_email_exists(
                    conn,
                    data.email,
                )

                if exists:
                    raise HTTPException(400, "Email already exists") 

                if data.role not in ["Admin", "Finance", "Store"]:
                    raise HTTPException(400, "Invalid role")           
                # -----------------------------
                # branch validation
                # -----------------------------

                if not data.branch_id:
                    raise HTTPException(400, "At least one branch is required")

                if len(data.branch) != len(data.branch_id):
                    raise HTTPException(400, "branch and branch_id count mismatch")

                for branch_id in data.branch_id:

                    branch = await conn.fetchrow(
                        f"""
                        SELECT branch_id
                        FROM "{tenant_schema}".ik_branch
                        WHERE branch_id = $1
                        """,
                        str(branch_id)
                    )

                    if not branch:
                        raise HTTPException(
                            400,
                            f"Invalid branch_id: {branch_id}"
                        )

                # -----------------------------
                # warehouse validation
                # -----------------------------
                if data.warehouse_code:
                    for whs_code in data.warehouse_code:
                        whs = await TenantUserRepository.validate_warehouse(
                            conn,
                            tenant_schema,
                            whs_code
                        )
                        if not whs:
                            raise HTTPException(
                                400,
                                f"Invalid warehouse_code: {whs_code}"
                            )

                # -----------------------------
                # item group validation
                # -----------------------------
                if data.item_group_code:
                    for ig_code in data.item_group_code:
                        ig = await TenantUserRepository.validate_item_group(
                            conn,
                            tenant_schema,
                            ig_code
                        )
                        if not ig:
                            raise HTTPException(
                                400,
                                f"Invalid item_group_code: {ig_code}"
                            )

                # create users_seq if not exists
                await conn.execute("""
                DO $$
                BEGIN
                    IF NOT EXISTS (
                        SELECT 1
                        FROM pg_class c
                        JOIN pg_namespace n
                            ON n.oid = c.relnamespace
                        WHERE c.relkind = 'S'
                        AND c.relname = 'users_seq'
                        AND n.nspname = 'ik_opspulse_b1'
                    ) THEN
                        CREATE SEQUENCE ik_opspulse_b1.users_seq START 1;
                    END IF;
                END$$;
                """)

                # create global_user_seq if not exists
                await conn.execute("""
                DO $$
                BEGIN
                    IF NOT EXISTS (
                        SELECT 1
                        FROM pg_class c
                        JOIN pg_namespace n
                            ON n.oid = c.relnamespace
                        WHERE c.relkind = 'S'
                        AND c.relname = 'global_user_seq'
                        AND n.nspname = 'ik_opspulse_b1'
                    ) THEN
                        CREATE SEQUENCE ik_opspulse_b1.global_user_seq START 1;
                    END IF;
                END$$;
                """)

                user_seq = await conn.fetchval(
                    "SELECT nextval('ik_opspulse_b1.users_seq')"
                )

                guser_seq = await conn.fetchval(
                    "SELECT nextval('ik_opspulse_b1.global_user_seq')"
                )

                user_id = f"USERS_{user_seq}"
                global_user_id = f"GUSER_{guser_seq}"
    
                raw_password = "User@123"
                hashed_password = PasswordEncoder.hash_password(raw_password)

                # -----------------------------
                # insert tenant user
                # -----------------------------
                await conn.execute(
                    f"""
                    INSERT INTO "{tenant_schema}".ik_users
                    (
                        user_id,
                        first_name,
                        last_name,
                        email,
                        role,
                        module_ids,
                        password,
                        is_active,
                        mobile_number,
                        schema_id,
                        branch,
                        branch_id,
                        warehouse,
                        warehouse_code,
                        item_group,
                        item_group_code,
                        created_by,
                        updated_by
                    )
                    VALUES
                    ($1,$2,$3,$4,$5,$6,$7,TRUE,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17)
                    """,
                    user_id,
                    data.first_name,
                    data.last_name,
                    data.email,
                    data.role,
                    json.dumps(data.module_ids),
                    hashed_password,
                    data.mobile_number,
                    tenant_schema,
                    json.dumps(data.branch or []),
                    json.dumps(data.branch_id or []),
                    json.dumps(data.warehouse or []),
                    json.dumps(data.warehouse_code or []),
                    json.dumps(data.item_group or []),
                    json.dumps(data.item_group_code or []),
                    created_by,
                    updated_by,
                )

                # -----------------------------
                # insert global user
                # -----------------------------
                await conn.execute(
                    """
                    INSERT INTO ik_opspulse_b1.ik_global_users
                    (
                        global_user_id,
                        user_id,
                        email,
                        role,
                        password,
                        company_name,
                        mobile_number,
                        schema_id,
                        first_name,
                        last_name,
                        created_by,
                        updated_by
                    )
                    VALUES
                    ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
                    """,
                    global_user_id,
                    user_id,
                    data.email,
                    data.role,
                    hashed_password,
                    "Tenant Company",
                    data.mobile_number,
                    tenant_schema,
                    data.first_name,
                    data.last_name,
                    created_by,
                    updated_by,
                )

                # -----------------------------
                # get tenant SMTP config
                # -----------------------------
                config = await conn.fetchrow(
                    """
                    SELECT
                        email_id,
                        email_pwd,
                        smtp_server,
                        smtp_port
                    FROM ik_opspulse_b1.ik_config
                    WHERE schema_id=$1
                    """,
                    tenant_schema,
                )

                # -----------------------------
                # send email (no password)
                # -----------------------------
                if config:

                    background_tasks.add_task(
                    send_user_onboard_email,
                    data.email,
                    data.first_name,
                    tenant_schema,
                    raw_password,   
                    f"{os.getenv('FRONTEND_URL')}/login",
                    config["smtp_server"],
                    config["smtp_port"],
                    config["email_id"],
                    config["email_pwd"],
                    )

        return {
            "message": "Tenant user created successfully",
            "status": "success",
            "tenant_user_id": user_id,
            "global_user_id": global_user_id,
            "password": raw_password
            }



    @staticmethod
    async def get_users_by_schema(schema_id, request, db_pool):

        role = getattr(request.state, "role", "ANONYMOUS")
        user_claims = getattr(request.state, "user", {})

        token_schema = user_claims.get("company_schema")

        if role not in ["SuperAdmin", "Admin"]:
            raise HTTPException(403, "Permission denied")

        if role != "SuperAdmin" and schema_id != token_schema:
            raise HTTPException(403, "Cross tenant access denied")

        async with db_pool.acquire() as conn:

            rows = await TenantUserRepository.get_users_by_schema(
                conn,
                schema_id,
            )

        users = [dict(r) for r in rows]

        return {
            "message": "Users fetched successfully",
            "schema_id": schema_id,
            "count": len(users),
            "users": users
            }    

    @staticmethod
    async def get_modules(request, db_pool):

        role = getattr(request.state, "role", "ANONYMOUS")

        if role not in ["SuperAdmin", "Admin"]:
            raise HTTPException(403, "Permission denied")

        async with db_pool.acquire() as conn:

            rows = await TenantUserRepository.get_modules(conn)

        modules = [
            {
                "module_id": row["global_module_id"],
                "module_name": row["global_module_name"]
            }
            for row in rows
        ]

        return {
            "status": "success",
            "count": len(modules),
            "modules": modules
        }  


        