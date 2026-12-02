from datetime import date, datetime, timedelta, timezone

import pytest

from app.models import EstadoRecurso, Reserva, Rol, TipoPrestamo, TipoRecurso
from app.services.reserva_service import (
    ConflictoReserva,
    PermisoReserva,
    confirmar_reserva,
    crear_reserva,
    listar_cola_reservas,
    validar_fecha_franja,
)
from app.models import EstadoReserva
from .helpers import crear_recurso, crear_usuario


def fecha_futura_lima():
    """Mañana en hora Lima, saltando sábado/domingo: la regla de horario
    laboral (Centro de Estudiantes/Infraestructura) rechaza esos días."""
    fecha = datetime.now(timezone(timedelta(hours=-5))).date() + timedelta(days=1)
    while fecha.weekday() >= 5:
        fecha += timedelta(days=1)
    return fecha


@pytest.mark.parametrize(
    ("tipo_recurso", "tipo_prestamo"),
    [
        (TipoRecurso.LIBRO, TipoPrestamo.SIMPLE),
        (TipoRecurso.DEPORTIVO, TipoPrestamo.SIMPLE),
        (TipoRecurso.ACADEMICO, TipoPrestamo.POR_CURSO),
    ],
)
def test_permite_reservar_los_tres_tipos_de_recurso(
    db_session, tipo_recurso, tipo_prestamo
):
    usuario = crear_usuario(db_session, tipo_recurso.value)
    recurso = crear_recurso(
        db_session, tipo_recurso, tipo_recurso.value, estado=EstadoRecurso.PRESTADO
    )
    fecha = fecha_futura_lima()

    reserva = crear_reserva(
        db_session,
        usuario_id=usuario.id,
        recurso_id=recurso.id,
        fecha=fecha,
        franja="10:00-12:00",
        tipo=tipo_prestamo,
    )

    assert reserva.recurso_id == recurso.id
    assert reserva.fecha == fecha
    assert reserva.prioridad == 0


def test_rechaza_fecha_pasada():
    ahora = datetime(2026, 6, 10, 12, 0, tzinfo=timezone(timedelta(hours=-5)))
    with pytest.raises(ConflictoReserva, match="fecha pasada"):
        validar_fecha_franja(date(2026, 6, 9), "10:00-12:00", ahora=ahora)


def test_rechaza_hora_de_inicio_pasada_en_el_dia_actual():
    ahora = datetime(2026, 6, 10, 12, 0, tzinfo=timezone(timedelta(hours=-5)))
    with pytest.raises(ConflictoReserva, match="ya comenzó"):
        validar_fecha_franja(date(2026, 6, 10), "10:00-13:00", ahora=ahora)


@pytest.mark.parametrize("franja", ["10-12", "25:00-26:00", "12:00-11:00", "09:00-09:00"])
def test_rechaza_franjas_invalidas(franja):
    ahora = datetime(2026, 6, 10, 12, 0, tzinfo=timezone(timedelta(hours=-5)))
    with pytest.raises(ConflictoReserva):
        validar_fecha_franja(date(2026, 6, 11), franja, ahora=ahora)


# --- Horario de atención (sábado/domingo, 8:00-19:00) -------------------------


@pytest.mark.parametrize(
    "fecha",
    [date(2026, 6, 13), date(2026, 6, 14)],  # sábado, domingo
)
def test_rechaza_reservar_sabado_o_domingo(fecha):
    ahora = datetime(2026, 6, 9, 12, 0, tzinfo=timezone(timedelta(hours=-5)))
    with pytest.raises(ConflictoReserva, match="sábados ni domingos"):
        validar_fecha_franja(fecha, "10:00-12:00", ahora=ahora)


@pytest.mark.parametrize("franja", ["06:00-08:00", "07:30-09:00", "18:00-20:00", "19:00-20:00"])
def test_rechaza_franja_fuera_de_8_a_19(franja):
    ahora = datetime(2026, 6, 9, 6, 0, tzinfo=timezone(timedelta(hours=-5)))
    with pytest.raises(ConflictoReserva, match="8:00 a 19:00"):
        validar_fecha_franja(date(2026, 6, 10), franja, ahora=ahora)


def test_permite_franja_justo_en_el_limite_de_8_a_19():
    ahora = datetime(2026, 6, 9, 6, 0, tzinfo=timezone(timedelta(hours=-5)))
    # No debe lanzar: 08:00 es la apertura, 19:00 el cierre, ambos inclusive.
    validar_fecha_franja(date(2026, 6, 10), "08:00-19:00", ahora=ahora)


def test_atiende_la_cola_en_orden_fifo_sin_prioridad_por_tipo(db_session):
    recurso = crear_recurso(
        db_session, TipoRecurso.ACADEMICO, "FIFO", estado=EstadoRecurso.PRESTADO
    )
    primero = crear_usuario(db_session, "PRIMERO")
    segundo = crear_usuario(db_session, "SEGUNDO")
    fecha = fecha_futura_lima()

    reserva_primera = crear_reserva(
        db_session,
        usuario_id=primero.id,
        recurso_id=recurso.id,
        fecha=fecha,
        franja="10:00-12:00",
        tipo=TipoPrestamo.POR_CURSO,
    )
    reserva_segunda = crear_reserva(
        db_session,
        usuario_id=segundo.id,
        recurso_id=recurso.id,
        fecha=fecha,
        franja="10:00-12:00",
        tipo=TipoPrestamo.EXCEPCIONAL,
    )

    cola = listar_cola_reservas(db_session, recurso.id)
    assert [reserva.id for reserva in cola] == [reserva_primera.id, reserva_segunda.id]

def test_schema_reserva_acepta_y_rechaza_el_formato_de_franja():
    from pydantic import ValidationError

    from app.schemas.reserva import ReservaCreate

    fecha = fecha_futura_lima()
    solicitud = ReservaCreate(recurso_id=1, fecha=fecha, franja="10:00-12:00")
    assert solicitud.franja == "10:00-12:00"

    with pytest.raises(ValidationError):
        ReservaCreate(recurso_id=1, fecha=fecha, franja="25:00-26:00")


def test_rechaza_reserva_activa_duplicada_del_mismo_usuario_y_slot(db_session):
    usuario = crear_usuario(db_session, "DUPLICADA")
    recurso = crear_recurso(
        db_session, TipoRecurso.LIBRO, "DUPLICADA", estado=EstadoRecurso.PRESTADO
    )
    fecha = fecha_futura_lima()
    crear_reserva(
        db_session,
        usuario_id=usuario.id,
        recurso_id=recurso.id,
        fecha=fecha,
        franja="10:00-12:00",
    )

    with pytest.raises(ConflictoReserva, match="Ya tienes una reserva activa"):
        crear_reserva(
            db_session,
            usuario_id=usuario.id,
            recurso_id=recurso.id,
            fecha=fecha,
            franja="10:00-12:00",
        )


def test_permite_que_otra_persona_entre_a_la_cola_del_mismo_slot(db_session):
    recurso = crear_recurso(
        db_session, TipoRecurso.LIBRO, "COLA", estado=EstadoRecurso.PRESTADO
    )
    primero = crear_usuario(db_session, "COLA1")
    segundo = crear_usuario(db_session, "COLA2")
    fecha = fecha_futura_lima()

    crear_reserva(
        db_session,
        usuario_id=primero.id,
        recurso_id=recurso.id,
        fecha=fecha,
        franja="10:00-12:00",
    )
    segunda = crear_reserva(
        db_session,
        usuario_id=segundo.id,
        recurso_id=recurso.id,
        fecha=fecha,
        franja="10:00-12:00",
    )

    assert segunda.usuario_id == segundo.id
    assert [reserva.usuario_id for reserva in listar_cola_reservas(db_session, recurso.id)] == [
        primero.id,
        segundo.id,
    ]


def test_permite_recrear_reserva_cancelada(db_session):
    usuario = crear_usuario(db_session, "RECREADA")
    recurso = crear_recurso(
        db_session, TipoRecurso.LIBRO, "RECREADA", estado=EstadoRecurso.PRESTADO
    )
    fecha = fecha_futura_lima()
    primera = crear_reserva(
        db_session,
        usuario_id=usuario.id,
        recurso_id=recurso.id,
        fecha=fecha,
        franja="10:00-12:00",
    )
    primera.estado = EstadoReserva.CANCELADA
    db_session.commit()

    segunda = crear_reserva(
        db_session,
        usuario_id=usuario.id,
        recurso_id=recurso.id,
        fecha=fecha,
        franja="10:00-12:00",
    )

    assert segunda.id != primera.id


def test_rechaza_reservar_recurso_en_mantenimiento(db_session):
    usuario = crear_usuario(db_session, "MANTENIMIENTO")
    recurso = crear_recurso(
        db_session,
        TipoRecurso.LIBRO,
        "MANTENIMIENTO",
        estado=EstadoRecurso.MANTENIMIENTO,
    )

    with pytest.raises(ConflictoReserva, match="mantenimiento"):
        crear_reserva(
            db_session,
            usuario_id=usuario.id,
            recurso_id=recurso.id,
            fecha=fecha_futura_lima(),
            franja="10:00-12:00",
        )


def test_rechaza_reservar_recurso_en_baja(db_session):
    usuario = crear_usuario(db_session, "BAJA")
    recurso = crear_recurso(
        db_session,
        TipoRecurso.LIBRO,
        "BAJA",
        estado=EstadoRecurso.BAJA,
    )

    with pytest.raises(ConflictoReserva, match="retirado"):
        crear_reserva(
            db_session,
            usuario_id=usuario.id,
            recurso_id=recurso.id,
            fecha=fecha_futura_lima(),
            franja="10:00-12:00",
        )


# --- Confirmación (puente reserva -> préstamo) --------------------------------


def test_confirma_reserva_pendiente_y_fija_plazo_de_recogida(db_session):
    usuario = crear_usuario(db_session, "CONFIRMA")
    custodio = crear_usuario(db_session, "CONFIRMA-CUST")
    custodio.roles.append(Rol.CUSTODIO_CE)
    db_session.commit()
    recurso = crear_recurso(
        db_session, TipoRecurso.LIBRO, "CONFIRMA", estado=EstadoRecurso.PRESTADO
    )
    reserva = crear_reserva(
        db_session,
        usuario_id=usuario.id,
        recurso_id=recurso.id,
        fecha=fecha_futura_lima(),
        franja="10:00-12:00",
    )
    ahora = datetime(2026, 6, 10, 9, 0, tzinfo=timezone(timedelta(hours=-5)))

    confirmada = confirmar_reserva(
        db_session, reserva_id=reserva.id, custodio_id=custodio.id, ahora=ahora
    )

    assert confirmada.estado == EstadoReserva.CONFIRMADA
    # Se guarda en UTC; SQLite devuelve el datetime sin tzinfo al releerlo.
    limite_esperado_utc = ahora.astimezone(timezone.utc).replace(tzinfo=None) + timedelta(
        hours=72
    )
    assert confirmada.fecha_limite_recogida == limite_esperado_utc


def test_confirmar_reserva_rechaza_custodio_de_otro_gestor(db_session):
    usuario = crear_usuario(db_session, "CONFIRMA-ROL")
    custodio_equivocado = crear_usuario(db_session, "CONFIRMA-ROL-CUST")
    custodio_equivocado.roles.append(Rol.CUSTODIO_CE)
    db_session.commit()
    # ACADEMICO lo administra INFRAESTRUCTURA, no Centro de Estudiantes.
    recurso = crear_recurso(
        db_session, TipoRecurso.ACADEMICO, "CONFIRMA-ROL", estado=EstadoRecurso.PRESTADO
    )
    reserva = crear_reserva(
        db_session,
        usuario_id=usuario.id,
        recurso_id=recurso.id,
        fecha=fecha_futura_lima(),
        franja="10:00-12:00",
        tipo=TipoPrestamo.POR_CURSO,
    )

    with pytest.raises(PermisoReserva, match="no administra"):
        confirmar_reserva(
            db_session, reserva_id=reserva.id, custodio_id=custodio_equivocado.id
        )


def test_confirmar_reserva_rechaza_estado_no_pendiente(db_session):
    usuario = crear_usuario(db_session, "CONFIRMA-ESTADO")
    custodio = crear_usuario(db_session, "CONFIRMA-ESTADO-CUST")
    custodio.roles.append(Rol.CUSTODIO_CE)
    db_session.commit()
    recurso = crear_recurso(
        db_session, TipoRecurso.LIBRO, "CONFIRMA-ESTADO", estado=EstadoRecurso.PRESTADO
    )
    reserva = crear_reserva(
        db_session,
        usuario_id=usuario.id,
        recurso_id=recurso.id,
        fecha=fecha_futura_lima(),
        franja="10:00-12:00",
    )
    confirmar_reserva(db_session, reserva_id=reserva.id, custodio_id=custodio.id)

    with pytest.raises(ConflictoReserva, match="PENDIENTE"):
        confirmar_reserva(db_session, reserva_id=reserva.id, custodio_id=custodio.id)


def test_vence_reserva_confirmada_sin_recoger_a_tiempo(db_session):
    usuario = crear_usuario(db_session, "VENCE-CONF")
    custodio = crear_usuario(db_session, "VENCE-CONF-CUST")
    custodio.roles.append(Rol.CUSTODIO_CE)
    db_session.commit()
    recurso = crear_recurso(
        db_session, TipoRecurso.LIBRO, "VENCE-CONF", estado=EstadoRecurso.PRESTADO
    )
    reserva = crear_reserva(
        db_session,
        usuario_id=usuario.id,
        recurso_id=recurso.id,
        fecha=fecha_futura_lima(),
        franja="10:00-12:00",
    )
    confirmada = confirmar_reserva(
        db_session, reserva_id=reserva.id, custodio_id=custodio.id
    )
    # Forzamos que el plazo de recogida ya pasó, sin esperar 72h reales.
    confirmada.fecha_limite_recogida = datetime.now(timezone.utc) - timedelta(hours=1)
    db_session.commit()

    cola = listar_cola_reservas(db_session, recurso.id)

    assert reserva.id not in [r.id for r in cola]
    db_session.refresh(reserva)
    assert reserva.estado == EstadoReserva.VENCIDA


def test_vence_reserva_pendiente_cuya_franja_ya_paso_sin_confirmar(db_session):
    usuario = crear_usuario(db_session, "VENCE-PEND")
    recurso = crear_recurso(db_session, TipoRecurso.LIBRO, "VENCE-PEND")
    # Se inserta directo (sin pasar por crear_reserva) porque la validación de
    # fecha/franja de crear_reserva no deja crear una reserva ya en el pasado.
    reserva = Reserva(
        usuario_id=usuario.id,
        recurso_id=recurso.id,
        fecha=date(2020, 1, 2),
        franja="10:00-12:00",
        estado=EstadoReserva.PENDIENTE,
    )
    db_session.add(reserva)
    db_session.commit()

    cola = listar_cola_reservas(db_session, recurso.id)

    assert reserva.id not in [r.id for r in cola]
    db_session.refresh(reserva)
    assert reserva.estado == EstadoReserva.VENCIDA
