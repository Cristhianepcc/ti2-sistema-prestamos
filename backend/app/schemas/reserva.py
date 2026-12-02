"""Schemas Pydantic para reservas (RF2, issue #24)."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from ..models.enums import EstadoReserva, TipoPrestamo
from .recurso import RecursoPublico


class ReservaCreate(BaseModel):
    """Datos que envía el cliente para solicitar una reserva."""

    recurso_id: int
    fecha: date
    franja: str = Field(
        min_length=11,
        max_length=11,
        pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]-(?:[01][0-9]|2[0-3]):[0-5][0-9]$",
    )
    # Default SIMPLE para clientes que todavía no envían el tipo.
    tipo: TipoPrestamo = TipoPrestamo.SIMPLE


class ReservaPublica(BaseModel):
    """Representación pública de una reserva."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    usuario_id: int
    recurso_id: int
    recurso: RecursoPublico
    fecha: date
    franja: str
    estado: EstadoReserva
    prioridad: int
    # Solo tiene valor desde que se confirma (PENDIENTE -> CONFIRMADA): plazo
    # para recoger antes de que la reserva venza sola.
    fecha_limite_recogida: datetime | None
    created_at: datetime
