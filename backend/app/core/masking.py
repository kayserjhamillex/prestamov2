from app.models import Rol


def can_see_personal_data(rol: Rol) -> bool:
    """ADMIN y CAJERO ven datos completos; COBRADOR y ANALISTA, enmascarados en listados."""
    return rol in (Rol.ADMIN, Rol.CAJERO)


def mask(value: str | None, visible: int = 3) -> str | None:
    if not value:
        return value
    if len(value) <= visible:
        return "*" * len(value)
    return "*" * (len(value) - visible) + value[-visible:]
