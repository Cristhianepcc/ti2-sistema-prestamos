"""Endpoints de reservas (RF2, issue #26)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Recurso, Reserva
from ..models.enums import EstadoReserva, Rol
from ..schemas.reserva import ReservaCreate, ReservaPublica
from ..security import UsuarioActual, require_role
from ..services.reserva_service import (
    ConflictoReserva,
    PermisoReserva,
    ReservaNoEncontrada,
    confirmar_reserva,
    crear_reserva,
    listar_cola_custodio,
    listar_cola_reservas,
    listar_reservas_usuario,
)

router = APIRouter(prefix="/reservas", tags=["reservas"])

_ROLES_CUSTODIO = (Rol.CUSTODIO_CE, Rol.CUSTODIO_INFRA, Rol.ADMINISTRADOR_SISTEMA)


@router.post(
    "",
    response_model=ReservaPublica,
    status_code=status.HTTP_201_CREATED,
)
def crear_reserva_endpoint(
    datos: ReservaCreate,
    usuario: UsuarioActual,
    db: Annotated[Session, Depends(get_db)],
) -> Reserva:
    """Crea una reserva para el usuario autenticado."""
    recurso = db.get(Recurso, datos.recurso_id)
    if recurso is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recurso no encontrado",
        )

    if recurso.disponible:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El recurso está disponible y no requiere una reserva",
        )

    try:
        return crear_reserva(
            db,
            usuario_id=usuario.id,
            recurso_id=datos.recurso_id,
            fecha=datos.fecha,
            franja=datos.franja,
            tipo=datos.tipo,
        )
    except ReservaNoEncontrada as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    except ConflictoReserva as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error


@router.get("", response_model=list[ReservaPublica])
def listar_reservas(
    usuario: UsuarioActual,
    db: Annotated[Session, Depends(get_db)],
    mias: bool | None = Query(default=None),
    recurso_id: int | None = Query(default=None),
) -> list[Reserva]:
    """Lista reservas: propias (`mias=true`), la cola de un recurso puntual
    (`recurso_id`) o, para un custodio, la cola de todo lo que administra."""
    if mias:
        return listar_reservas_usuario(db, usuario.id)

    if usuario.tiene_rol(*_ROLES_CUSTODIO):
        if recurso_id is not None:
            return listar_cola_reservas(db, recurso_id)
        return listar_cola_custodio(db, usuario.roles)

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Usa mias=true para consultar tus reservas",
    )


@router.post(
    "/{id}/confirmar",
    response_model=ReservaPublica,
    dependencies=[Depends(require_role(Rol.CUSTODIO_CE, Rol.CUSTODIO_INFRA))],
)
def confirmar_reserva_endpoint(
    id: int,
    usuario: UsuarioActual,
    db: Annotated[Session, Depends(get_db)],
) -> Reserva:
    """Confirma una reserva PENDIENTE: arranca el plazo para que la recojan."""
    try:
        return confirmar_reserva(db, reserva_id=id, custodio_id=usuario.id)
    except ReservaNoEncontrada as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    except PermisoReserva as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(error)
        ) from error
    except ConflictoReserva as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error


@router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def cancelar_reserva(
    id: int,
    usuario: UsuarioActual,
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Cancela una reserva pendiente si pertenece al usuario autenticado."""
    reserva = db.get(Reserva, id)
    if reserva is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Reserva no encontrada",
        )

    if reserva.usuario_id != usuario.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo el dueño de la reserva puede cancelarla",
        )

    if reserva.estado != EstadoReserva.PENDIENTE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Solo se pueden cancelar reservas pendientes",
        )

    reserva.estado = EstadoReserva.CANCELADA
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
