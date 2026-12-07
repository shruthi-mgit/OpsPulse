from fastapi import HTTPException
import json


async def validate_branch(
    current_user: dict,
    db_pool,
    branch_id: str
):
    """
    Validate whether the logged-in user has access to the given branch.
    """

    user_id = current_user.get("user_id")
    tenant_schema = current_user.get("company_schema")

    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="Invalid user session"
        )

    # Admins and SuperAdmins have access to all branches
    role = current_user.get("role")
    roles = current_user.get("roles", [])
    if role in ["Admin", "SuperAdmin"] or any(r in ["Admin", "SuperAdmin"] for r in roles):
        return True

    async with db_pool.acquire() as conn:

        user = await conn.fetchrow(
            f"""
            SELECT branch_id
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

        branch_ids = user["branch_id"]

        if branch_ids is None:
            branch_ids = []

        # Handle JSON string if returned as text
        if isinstance(branch_ids, str):
            branch_ids = json.loads(branch_ids)

        if str(branch_id) not in [str(x) for x in branch_ids]:
            raise HTTPException(
                status_code=403,
                detail="You don't have permission to access this branch."
            )

        return True