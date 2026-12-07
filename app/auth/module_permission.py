"""
Module Permission Validation
"""

from fastapi import HTTPException
import json


async def validate_module(
    current_user: dict,
    db_pool,
    module_code: str
):
    """
    Validate whether logged-in user has access to the given module.

    Args:
        current_user: Returned from get_current_user()
        db_pool: Database pool
        module_code: Module to validate (MOD001, MOD002...)

    Raises:
        HTTPException(401): Invalid user
        HTTPException(403): Module access denied
    """

    user_id = current_user.get("user_id")
    tenant_schema = current_user.get("company_schema")

    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="Invalid user session"
        )

    # Admins and SuperAdmins have access to all modules
    role = current_user.get("role")
    roles = current_user.get("roles", [])
    if role in ["Admin", "SuperAdmin"] or any(r in ["Admin", "SuperAdmin"] for r in roles):
        return True

    async with db_pool.acquire() as conn:

        user = await conn.fetchrow(
            f"""
            SELECT module_ids
            FROM "{tenant_schema}".ik_users
            WHERE user_id = $1
              AND is_active = TRUE
            """,
            user_id
        )

        if not user:
            raise HTTPException(
                status_code=401,
                detail="User not found"
            )

        module_ids = user["module_ids"]

        if module_ids is None:
            module_ids = []

        # Handle JSON string if returned as text
        if isinstance(module_ids, str):
            module_ids = json.loads(module_ids)

        if module_code not in module_ids:
            raise HTTPException(
                status_code=403,
                detail="You don't have permission to access this module."
            )

        return True