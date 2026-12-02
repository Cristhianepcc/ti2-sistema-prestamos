"""Reglas de negocio de préstamos (RF3, issue #30)."""

from datetime import datetime, time, timedelta, timezone
from typing import Any, Mapping

from sqlalchemy import update
from sqlalchemy.orm import Session

from ..models.enums import (
    EstadoPrestamo,
    EstadoRecurso,
    Gestor,
    ModalidadUso,
    Rol,
    TipoPrestamo,
    TipoRecurso,
)
from ..models.prestamo import Garantia, Prestamo
from ..models.recurso import Recurso
from ..models.reserva import Reserva
from ..models.usuario import Usuario
from ..models.enums import EstadoReserva
from .sancion_service import mensaje_bloqueo, registrar_sanciones_por_devolucion, sancion_bloqueante
from .invariantes import (
    ZONA_LIMA,
    FueraDeHorarioLaboral,
    TipoRecursoIncompatible,
    siguiente_dia_laboral,
    validar_dia_laboral,
    validar_hora_laboral,
    validar_tipo_recurso,
)


class ErrorPrestamo(Exception):
    """Error de negocio o de registro relacionado con un préstamo."""


class ConflictoPrestamo(ErrorPrestamo):
    """La operación contradice una regla de negocio."""


class PermisoPrestamo(ErrorPrestamo):
    """El custodio no administra el recurso del préstamo."""


class RegistroPrestamoNoEncontrado(ErrorPrestamo):
    """No se encontró el préstamo, recurso o usuario indicado."""


# Plazos provisionales hasta que el equipo defina duraciones oficiales (#30).
# DEPORTIVO no está acá: por docs/00-contexto-alcance-propuesta.md §5 es
# préstamo del mismo día y su plazo se calcula aparte (fin del día de entrega).
_PLAZOS_POR_DEFECTO: dict[tuple[TipoRecurso, TipoPrestamo], timedelta] = {
    (TipoRecurso.LIBRO, TipoPrestamo.SIMPLE): timedelta(days=7),
    (TipoRecurso.ACADEMICO, TipoPrestamo.POR_CURSO): timedelta(days=1),
    (TipoRecurso.ACADEMICO, TipoPrestamo.EXCEPCIONAL): timedelta(days=3),
}


def _calcular_fecha_limite(
    tipo_recurso: TipoRecurso,
    tipo_prestamo: TipoPrestamo,
    fecha_entrega: datetime,
) -> datetime:
    """Calcula el plazo cuando el custodio no envía `fecha_limite`."""
    if tipo_recurso == TipoRecurso.DEPORTIVO:
        return datetime.combine(
            fecha_entrega.date(), time(23, 59, 59), tzinfo=fecha_entrega.tzinfo
        )

    plazo = _PLAZOS_POR_DEFECTO.get((tipo_recurso, tipo_prestamo), timedelta(days=7))
    limite = fecha_entrega + plazo
    # Plazos cortos (1 o 3 días) pueden caer sábado/domingo aunque la entrega
    # haya sido en horario laboral (ej. jueves + 3 días = domingo). Si eso
    # pasa, se corre al lunes siguiente: no tendría sentido vencer un día que
    # nadie trabaja y en el que el prestatario no puede devolver.
    dia_corregido = siguiente_dia_laboral(limite.date())
    if dia_corregido != limite.date():
        limite = limite.replace(
            year=dia_corregido.year, month=dia_corregido.month, day=dia_corregido.day
        )
    return limite


def _validar_sancion_activa(db: Session, usuario_id: int) -> None:
    sancion = sancion_bloqueante(db, usuario_id)
    if sancion is not None:
        raise ConflictoPrestamo(mensaje_bloqueo(sancion))


def crear_prestamo(
    db: Session,
    *,
    recurso_id: int,
    prestatario_id: int,
    registrado_por_id: int,
    tipo_prestamo: TipoPrestamo,
    modalidad_uso: ModalidadUso,
    fecha_limite: datetime | None = None,
    reserva_id: int | None = None,
    solicitud_id: int | None = None,
    condicion_entrega: str | None = None,
    garantia: Mapping[str, Any] | None = None,
    commit: bool = True,
    ahora: datetime | None = None,
) -> Prestamo:
    """Registra un préstamo activo y marca el recurso como prestado.

    `ahora` es un parámetro de prueba (igual que en
    `reserva_service.validar_fecha_franja`): por defecto es la hora real.
    """
    if registrado_por_id == prestatario_id:
        raise ConflictoPrestamo("El registrador no puede ser el prestatario")

    ahora = ahora or datetime.now(timezone.utc)
    ahora_lima = ahora.astimezone(ZONA_LIMA)
    # Centro de Estudiantes e Infraestructura no atienden fines de semana ni
    # fuera de 8:00-19:00: un préstamo se entrega "ahora", así que si nadie
    # está trabajando en este instante, no se puede registrar la entrega.
    try:
        validar_dia_laboral(ahora_lima.date())
        validar_hora_laboral(ahora_lima.time())
    except FueraDeHorarioLaboral as e:
        raise ConflictoPrestamo(str(e)) from e

    recurso = db.get(Recurso, recurso_id)
    if recurso is None:
        raise RegistroPrestamoNoEncontrado("Recurso no encontrado")

    prestatario = db.get(Usuario, prestatario_id)
    if prestatario is None:
        raise RegistroPrestamoNoEncontrado("Prestatario no encontrado")

    registrador = db.get(Usuario, registrado_por_id)
    if registrador is None:
        raise RegistroPrestamoNoEncontrado("Registrador no encontrado")

    if not recurso.disponible:
        raise ConflictoPrestamo("El recurso no está disponible")

    # Invariante tipo ↔ recurso compartido con solicitud_service.
    try:
        validar_tipo_recurso(tipo_prestamo, recurso)
    except TipoRecursoIncompatible as e:
        raise ConflictoPrestamo(str(e)) from e

    if (
        tipo_prestamo == TipoPrestamo.EXCEPCIONAL
        and modalidad_uso != ModalidadUso.RETIRO_TEMPORAL
    ):
        raise ConflictoPrestamo(
            "El préstamo EXCEPCIONAL requiere modalidad RETIRO_TEMPORAL"
        )

    _validar_sancion_activa(db, prestatario_id)

    reserva: Reserva | None = None
    if reserva_id is not None:
        reserva = db.get(Reserva, reserva_id)
        if (
            reserva is None
            or reserva.recurso_id != recurso_id
            or reserva.usuario_id != prestatario_id
            or reserva.estado != EstadoReserva.CONFIRMADA
        ):
            raise ConflictoPrestamo(
                "La reserva no está confirmada o no corresponde a este préstamo"
            )

    if fecha_limite is None:
        fecha_limite = _calcular_fecha_limite(recurso.tipo_recurso, tipo_prestamo, ahora)

    datos_garantia = Garantia(**dict(garantia)) if garantia is not None else None
    prestamo = Prestamo(
        recurso_id=recurso_id,
        prestatario_id=prestatario_id,
        registrado_por_id=registrado_por_id,
        reserva_id=reserva_id,
        solicitud_id=solicitud_id,
        fecha_limite=fecha_limite,
        tipo_prestamo=tipo_prestamo,
        modalidad_uso=modalidad_uso,
        condicion_entrega=condicion_entrega,
        garantia=datos_garantia,
    )
    recurso.estado = EstadoRecurso.PRESTADO
    db.add(prestamo)
    if reserva is not None:
        reserva.estado = EstadoReserva.ATENDIDA

    try:
        db.flush()
        if commit:
            db.commit()
            db.refresh(prestamo)
    except Exception:
        db.rollback()
        raise

    return prestamo


def registrar_devolucion(
    db: Session,
    *,
    prestamo_id: int,
    condicion_devolucion: str | None = None,
    danado: bool = False,
    perdido: bool = False,
    actor_usuario_id: int | None = None,
    ahora: datetime | None = None,
) -> Prestamo:
    """Registra la devolución y actualiza el estado del recurso."""
    prestamo = db.get(Prestamo, prestamo_id)
    if prestamo is None:
        raise RegistroPrestamoNoEncontrado("Préstamo no encontrado")

    if prestamo.estado not in (EstadoPrestamo.ACTIVO, EstadoPrestamo.ATRASADO):
        raise ConflictoPrestamo("Solo se pueden devolver préstamos activos o atrasados")

    recurso = db.get(Recurso, prestamo.recurso_id)
    if recurso is None:
        raise RegistroPrestamoNoEncontrado("Recurso del préstamo no encontrado")

    if actor_usuario_id is not None:
        actor = db.get(Usuario, actor_usuario_id)
        rol_requerido = (
            Rol.CUSTODIO_CE
            if recurso.gestor == Gestor.CENTRO_ESTUDIANTES
            else Rol.CUSTODIO_INFRA
        )
        if actor is None or not actor.activo or not actor.tiene_rol(rol_requerido):
            raise PermisoPrestamo("El custodio no administra el recurso de este préstamo")

    prestamo.estado = EstadoPrestamo.DEVUELTO
    fecha_devolucion = ahora or datetime.now(timezone.utc)
    fecha_devolucion = (
        fecha_devolucion
        if fecha_devolucion.tzinfo is not None
        else fecha_devolucion.replace(tzinfo=timezone.utc)
    ).astimezone(timezone.utc)
    prestamo.fecha_devolucion = fecha_devolucion
    prestamo.condicion_devolucion = condicion_devolucion
    prestamo.danado = danado
    prestamo.perdido = perdido

    if perdido:
        # La pérdida retira el recurso original del catálogo.
        recurso.estado = EstadoRecurso.BAJA
    elif danado:
        # El recurso dañado queda fuera de circulación hasta su reparación.
        recurso.estado = EstadoRecurso.MANTENIMIENTO
    else:
        recurso.estado = EstadoRecurso.DISPONIBLE

    if perdido or danado:
        db.query(Reserva).filter(
            Reserva.recurso_id == recurso.id,
            Reserva.estado == EstadoReserva.PENDIENTE,
        ).update(
            {Reserva.estado: EstadoReserva.CANCELADA},
            synchronize_session=False,
        )

    registrar_sanciones_por_devolucion(
        db,
        prestamo=prestamo,
        danado=danado,
        perdido=perdido,
        actor_usuario_id=actor_usuario_id,
        ahora=fecha_devolucion,
    )
    try:
        db.commit()
        db.refresh(prestamo)
    except Exception:
        db.rollback()
        raise

    return prestamo


def marcar_prestamos_atrasados(db: Session) -> int:
    """Marca como ATRASADOS los préstamos activos cuyo plazo ya venció."""
    consulta = (
        update(Prestamo)
        .where(
            Prestamo.estado == EstadoPrestamo.ACTIVO,
            Prestamo.fecha_limite < datetime.now(timezone.utc),
        )
        .values(estado=EstadoPrestamo.ATRASADO)
        .execution_options(synchronize_session=False)
    )

    try:
        resultado = db.execute(consulta)
        db.commit()
    except Exception:
        db.rollback()
        raise

    return resultado.rowcount or 0
