"""
Configuración central de la aplicación.

Todo lo sensible (tokens de admin, porcentaje de comisión, etc.) se lee de
variables de entorno para no dejarlo hardcodeado en el repositorio.
"""
import os
from functools import lru_cache


class Settings:
    # Token que solo el administrador (tú) conoce. Se usa para todos los
    # endpoints de /api/admin/*. Cámbialo en producción vía variable de entorno:
    #   export INDRIVE_OPT_ADMIN_TOKEN="algo-largo-y-aleatorio"
    ADMIN_TOKEN: str = os.getenv("INDRIVE_OPT_ADMIN_TOKEN", "cambiar-este-token-en-produccion")

    # Porcentaje por defecto que se cobra sobre la ganancia adicional negociada
    # por el conductor en un viaje sugerido por el motor (0.15 = 15%).
    PORCENTAJE_COMISION_DEFECTO: float = float(os.getenv("INDRIVE_OPT_COMISION", "0.15"))

    # Planes de suscripción por horas disponibles (horas -> precio en RD$).
    # Esto es solo referencia para el panel admin; el cobro real ocurre por
    # fuera del sistema (transferencia bancaria) y tú activas el plan a mano.
    PLANES_HORAS: dict = {
        6: 150,
        8: 190,
        12: 260,
    }

    # Ruta de la base de datos SQLite
    DATABASE_URL: str = os.getenv(
        "INDRIVE_OPT_DB_URL", "sqlite:///./indrive_optimizer.db"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
