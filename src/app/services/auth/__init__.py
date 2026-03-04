"""Authentication and user management services."""

from app.services.auth.users import (
    UserDisabledError,
    activate_user,
    create_admin_user,
    create_user,
    deactivate_user,
    generate_api_key,
    get_admin_count,
    get_or_create_user_by_phone,
    get_user_by_api_key,
    get_user_by_email,
    get_user_by_phone,
    get_user_main_thread,
    hash_api_key,
    regenerate_api_key,
    set_user_admin,
    update_last_seen,
)

__all__ = [
    "UserDisabledError",
    "activate_user",
    "create_admin_user",
    "create_user",
    "deactivate_user",
    "generate_api_key",
    "get_admin_count",
    "get_or_create_user_by_phone",
    "get_user_by_api_key",
    "get_user_by_email",
    "get_user_by_phone",
    "get_user_main_thread",
    "hash_api_key",
    "regenerate_api_key",
    "set_user_admin",
    "update_last_seen",
]
