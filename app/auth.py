"""
Autenticación mínima, suficiente para un proyecto de grado con un solo
admin (tú) y conductores que se vinculan por token de dispositivo.

- Admin: header  `X-Admin-Token: <token>`  contra settings.ADMIN_TOKEN.
- Conductor: header `X-Device-Token: <token>` contra Usuario.token_dispositivo.

No hay contraseñas ni JWT porque no hace falta para el alcance actual;
está documentado como mejora futura en docs/DECISIONES_TECNICAS.md.
"""
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Usuario, EstadoUsuario

settings = get_settings()


def requerir_admin(x_admin_token: str = Header(...)) -> None:
    if x_admin_token != settings.ADMIN_TOKEN:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token de administrador inválido.")


def requerir_usuario(
    x_device_token: str = Header(...),
    db: Session = Depends(get_db),
) -> Usuario:
    usuario = db.query(Usuario).filter_by(token_dispositivo=x_device_token).first()
    if usuario is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Dispositivo no registrado.")
    if usuario.estado == EstadoUsuario.SUSPENDIDO:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cuenta suspendida por el administrador.")
    return usuario
