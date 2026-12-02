"""Reglas de negocio de reservas (RF2, issue #25)."""

import re
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models.enums import EstadoRecurso, EstadoReserva, Gestor, Rol, TipoPrestamo, TipoRecurso
from ..models.recurso import Recurso
from ..models.reserva import Reserva
from ..models.usuario import Usuario
from .invariantes import (
    ZONA_LIMA,
    FueraDeHorarioLaboral,
    validar_dia_laboral,
    validar_hora_laboral,
)
from .sancion_service import mensaje_bloqueo, sancion_bloqueante


class ErrorReserva(Exception):
    """Error de negocio relacionado con una reserva."""


class ConflictoReserva(ErrorReserva):
    """La operación contradice una regla de negocio."""


class ReservaNoEncontrada(ErrorReserva):
    """No se encontró el recurso indicado para la reserva."""


class PermisoReserva(ErrorReserva):
    """El usuario autenticado no tiene permiso para la transición."""


_FORMATO_FRANJA = re.compile(
    r"(?P<inicio>(?:[01][0-9]|2[0-3]):[0-5][0-9])-"
    r"(?P<fin>(?:[01][0-9]|2[0-3]):[0-5][0-9])"
)

# Plazo para recoger una reserva ya CONFIRMADA antes de que venza sola.
# Mismo valor que sancion_service.DURACION_BLOQUEO_RETRASO, por coherencia
# interna (no hay ningún requisito de negocio que fije un número distinto).
DURACION_ESPERA_RECOGIDA = timedelta(hours=72)


def validar_fecha_franja(
    fecha: date, franja: str, *, ahora: datetime | None = None
) -> str:
    """Valida una reserva futura y devuelve la franja normalizada."""
    ahora = ahora or datetime.now(ZONA_LIMA)
    franja = franja.strip()
    coincidencia = _FORMATO_FRANJA.fullmatch(franja)
    if coincidencia is None:
        raise ConflictoReserva(
            "La franja debe tener el formato HH:MM-HH:MM en horario de 24 horas"
        )

    inicio = time.fromisoformat(coincidencia.group("inicio"))
    fin = time.fromisoformat(coincidencia.group("fin"))
    if fin <= inicio:
        raise ConflictoReserva("La hora final debe ser posterior a la hora inicial")
    if fecha < ahora.date():
        raise ConflictoReserva("No se puede reservar en una fecha pasada")
    if fecha == ahora.date() and inicio <= ahora.time().replace(tzinfo=None):
        raise ConflictoReserva("No se puede reservar una franja que ya comenzó")
    # Centro de Estudiantes e Infraestructura no atienden fines de semana ni
    # fuera de 8:00-19:00: no tiene sentido dejar reservar una franja que
    # nadie va a poder confirmar ni entregar.
    try:
        validar_dia_laboral(fecha)
        validar_hora_laboral(inicio, fin)
    except FueraDeHorarioLaboral as e:
        raise ConflictoReserva(str(e)) from e
    return franja


def _validar_tipo_recurso(tipo: TipoPrestamo, recurso: Recurso) -> None:
    """Mismo invariante tipo↔recurso que `prestamo_service.crear_prestamo`:
    esto evita asignar a un recurso un tipo de préstamo que no le corresponde."""
    if tipo == TipoPrestamo.SIMPLE:
        if recurso.tipo_recurso not in (TipoRecurso.LIBRO, TipoRecurso.DEPORTIVO):
            raise ConflictoReserva(
                "El tipo SIMPLE solo se admite para libros e implementos deportivos"
            )
    elif recurso.tipo_recurso != TipoRecurso.ACADEMICO:
        raise ConflictoReserva(
            "Los tipos POR_CURSO y EXCEPCIONAL solo se admiten para implementos académicos"
        )


def _validar_sancion_activa(db: Session, usuario_id: int) -> None:
    sancion = sancion_bloqueante(db, usuario_id)
    if sancion is not None:
        raise ConflictoReserva(mensaje_bloqueo(sancion))


def _fin_franja(fecha: date, franja: str) -> datetime:
    """Instante (en ZONA_LIMA) en que termina la franja reservada."""
    fin = time.fromisoformat(_FORMATO_FRANJA.fullmatch(franja).group("fin"))
    return datetime.combine(fecha, fin, tzinfo=ZONA_LIMA)


def _con_tz(valor: datetime) -> datetime:
    """SQLite devuelve los DateTime(timezone=True) sin tzinfo al releerlos:
    se asume UTC (mismo criterio que sancion_service._normalizar_datetime),
    porque siempre se guardan ya convertidos a UTC."""
    return valor if valor.tzinfo is not None else valor.replace(tzinfo=timezone.utc)


def _vencer_reservas_expiradas(
    db: Session,
    *,
    ahora: datetime | None = None,
    recurso_id: int | None = None,
    usuario_id: int | None = None,
) -> list[Reserva]:
    """Vence reservas que ya no tiene sentido seguir esperando: una
    CONFIRMADA que no se recogió dentro del plazo, o una PENDIENTE cuya
    franja ya pasó sin llegar a confirmarse.

    Evaluación perezosa (al consultar), igual que
    `sancion_service._vencer_sanciones_expiradas`: no hay ningún job en
    segundo plano (el único precedente de eso en el repo,
    `prestamo_service.marcar_prestamos_atrasados`, nunca lo invoca nadie).
    """
    ahora = ahora or datetime.now(ZONA_LIMA)
    consulta = select(Reserva).where(
        Reserva.estado.in_((EstadoReserva.PENDIENTE, EstadoReserva.CONFIRMADA))
    )
    if recurso_id is not None:
        consulta = consulta.where(Reserva.recurso_id == recurso_id)
    if usuario_id is not None:
        consulta = consulta.where(Reserva.usuario_id == usuario_id)

    vencidas = []
    for reserva in db.scalars(consulta.with_for_update()):
        vence = (
            reserva.estado == EstadoReserva.CONFIRMADA
            and reserva.fecha_limite_recogida is not None
            and _con_tz(reserva.fecha_limite_recogida) <= ahora
        ) or (
            reserva.estado == EstadoReserva.PENDIENTE
            and _fin_franja(reserva.fecha, reserva.franja) <= ahora
        )
        if vence:
            reserva.estado = EstadoReserva.VENCIDA
            vencidas.append(reserva)
    if vencidas:
        db.flush()
    return vencidas


def _obtener_reserva(db: Session, reserva_id: int) -> Reserva:
    reserva = db.scalar(
        select(Reserva)
        .options(selectinload(Reserva.recurso))
        .where(Reserva.id == reserva_id)
        .with_for_update()
    )
    if reserva is None:
        raise ReservaNoEncontrada("Reserva no encontrada")
    return reserva


def _obtener_actor(db: Session, actor_id: int) -> Usuario:
    actor = db.get(Usuario, actor_id)
    if actor is None or not actor.activo:
        raise PermisoReserva("Usuario no autorizado")
    return actor


def _rol_custodio_reserva(recurso: Recurso) -> Rol:
    if recurso.gestor == Gestor.CENTRO_ESTUDIANTES:
        return Rol.CUSTODIO_CE
    return Rol.CUSTODIO_INFRA


def confirmar_reserva(
    db: Session,
    *,
    reserva_id: int,
    custodio_id: int,
    ahora: datetime | None = None,
) -> Reserva:
    """Confirma una reserva PENDIENTE: a partir de ahora el usuario tiene
    `DURACION_ESPERA_RECOGIDA` para recogerla antes de que venza sola."""
    ahora = ahora or datetime.now(ZONA_LIMA)
    reserva = _obtener_reserva(db, reserva_id)
    custodio = _obtener_actor(db, custodio_id)
    if not custodio.tiene_rol(_rol_custodio_reserva(reserva.recurso)):
        raise PermisoReserva("El custodio no administra el recurso de esta reserva")

    _vencer_reservas_expiradas(db, ahora=ahora, recurso_id=reserva.recurso_id)
    if reserva.estado != EstadoReserva.PENDIENTE:
        raise ConflictoReserva("Solo se puede confirmar una reserva PENDIENTE")

    reserva.estado = EstadoReserva.CONFIRMADA
    # Se guarda en UTC: un naive leído de vuelta de SQLite se asume UTC
    # (_con_tz), así que hay que ser consistentes al escribir.
    reserva.fecha_limite_recogida = ahora.astimezone(timezone.utc) + DURACION_ESPERA_RECOGIDA

    try:
        db.commit()
        db.refresh(reserva)
    except Exception:
        db.rollback()
        raise
    return reserva


def listar_reservas_usuario(db: Session, usuario_id: int) -> list[Reserva]:
    """Lista las reservas del usuario, venciendo antes las que correspondan."""
    _vencer_reservas_expiradas(db, usuario_id=usuario_id)
    consulta = select(Reserva).where(Reserva.usuario_id == usuario_id)
    return list(db.scalars(consulta))


def crear_reserva(
    db: Session,
    *,
    usuario_id: int,
    recurso_id: int,
    fecha: date,
    franja: str,
    tipo: TipoPrestamo = TipoPrestamo.SIMPLE,
) -> Reserva:
    """Crea una reserva pendiente tras validar fecha, hora y tipo de recurso."""
    franja = validar_fecha_franja(fecha, franja)
    recurso = db.get(Recurso, recurso_id)
    if recurso is None:
        raise ReservaNoEncontrada("Recurso no encontrado")
    if recurso.estado == EstadoRecurso.MANTENIMIENTO:
        raise ConflictoReserva("Un recurso en mantenimiento no se puede reservar")
    _validar_tipo_recurso(tipo, recurso)

    _vencer_reservas_expiradas(db, recurso_id=recurso_id, usuario_id=usuario_id)

    duplicada = db.scalar(
        select(Reserva.id)
        .where(
            Reserva.usuario_id == usuario_id,
            Reserva.recurso_id == recurso_id,
            Reserva.fecha == fecha,
            Reserva.franja == franja,
            Reserva.estado.in_((EstadoReserva.PENDIENTE, EstadoReserva.CONFIRMADA)),
        )
        .limit(1)
    )
    if duplicada is not None:
        raise ConflictoReserva(
            "Ya tienes una reserva activa para este recurso, fecha y franja"
        )

    _validar_sancion_activa(db, usuario_id)

    reserva = Reserva(
        usuario_id=usuario_id,
        recurso_id=recurso_id,
        fecha=fecha,
        franja=franja,
        prioridad=0,  # campo legado; la cola se resuelve solo por FIFO.
    )
    db.add(reserva)

    try:
        db.commit()
        db.refresh(reserva)
    except Exception:
        db.rollback()
        raise

    return reserva


def listar_cola_reservas(db: Session, recurso_id: int) -> list[Reserva]:
    """Lista la cola de un recurso en orden FIFO de creación: reservas
    PENDIENTE (esperando turno) y CONFIRMADA (esperando que las recojan)."""
    _vencer_reservas_expiradas(db, recurso_id=recurso_id)
    consulta = (
        select(Reserva)
        .where(
            Reserva.recurso_id == recurso_id,
            Reserva.estado.in_((EstadoReserva.PENDIENTE, EstadoReserva.CONFIRMADA)),
        )
        .order_by(Reserva.created_at.asc(), Reserva.id.asc())
    )
    return list(db.scalars(consulta))


def listar_cola_custodio(db: Session, roles: list[Rol]) -> list[Reserva]:
    """Lista, para un custodio, la cola de todos los recursos que administra
    (según el gestor de cada rol), sin tener que pedirla recurso por recurso."""
    gestores = []
    if Rol.CUSTODIO_CE in roles:
        gestores.append(Gestor.CENTRO_ESTUDIANTES)
    if Rol.CUSTODIO_INFRA in roles:
        gestores.append(Gestor.INFRAESTRUCTURA)
    if not gestores:
        return []

    _vencer_reservas_expiradas(db)
    consulta = (
        select(Reserva)
        .join(Recurso, Reserva.recurso_id == Recurso.id)
        .where(
            Recurso.gestor.in_(gestores),
            Reserva.estado.in_((EstadoReserva.PENDIENTE, EstadoReserva.CONFIRMADA)),
        )
        .order_by(Reserva.created_at.asc(), Reserva.id.asc())
    )
    return list(db.scalars(consulta))
