"""Calificación interna estilo SBS según días de atraso. Lógica pura."""

DEFAULT_RANGOS = {"NORMAL": 8, "CPP": 30, "DEFICIENTE": 60, "DUDOSO": 120}


def calificar(dias_atraso: int, rangos: dict[str, int] | None = None) -> str:
    r = rangos or DEFAULT_RANGOS
    for categoria in ("NORMAL", "CPP", "DEFICIENTE", "DUDOSO"):
        if dias_atraso <= int(r[categoria]):
            return categoria
    return "PERDIDA"
