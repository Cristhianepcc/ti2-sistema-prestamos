from datetime import datetime, timedelta, timezone

import pytest

from app.models import (
    EstadoPrestamo,
    EstadoRecurso,
    EstadoReserva,
    ModalidadUso,
    Rol,
    TipoPrestamo,
    TipoRecurso,
)
from app.services.invariantes import ZONA_LIMA
from app.services.prestamo_service import (
    ConflictoPrestamo,
    PermisoPrestamo,
    crear_prestamo,
    registrar_devolucion,
)
from app.services.reserva_service import confirmar_reserva, crear_reserva
from .helpers import crear_recurso, crear_usuario

# Martes 10:00 Lima: dentro del horario de Centro de Estudiantes/Infraestructura
# (8:00-19:00, lunes a viernes), para que estos tests no dependan de la hora
# real en que corre la suite.
AHORA_LABORAL = datetime(2026, 6, 9, 10, 0, tzinfo=ZONA_LIMA)


def _fecha_futura_lima():
    """Mañana en hora Lima, saltando sábado/domingo (igual que en
    test_reserva_service.py): crear_reserva valida contra la hora real."""
    fecha = datetime.now(ZONA_LIMA).date() + timedelta(days=1)
    while fecha.weekday() >= 5:
        fecha += timedelta(days=1)
    return fecha


def test_crea_prestamo_y_actualiza_estado_del_recurso(db_session):
    prestatario = crear_usuario(db_session, "PRESTATARIO")
    custodio = crear_usuario(db_session, "CUSTODIO")
    recurso = crear_recurso(db_session, TipoRecurso.LIBRO, "PRESTAMO")

    prestamo = crear_prestamo(
        db_session,
        recurso_id=recurso.id,
        prestatario_id=prestatario.id,
        registrado_por_id=custodio.id,
        tipo_prestamo=TipoPrestamo.SIMPLE,
        modalidad_uso=ModalidadUso.EN_SITIO,
        ahora=AHORA_LABORAL,
    )

    assert prestamo.estado == EstadoPrestamo.ACTIVO
    assert recurso.estado == EstadoRecurso.PRESTADO


def test_devolucion_libera_el_recurso(db_session):
    prestatario = crear_usuario(db_session, "DEVOLUCION")
    custodio = crear_usuario(db_session, "CUSTODIODEV")
    recurso = crear_recurso(db_session, TipoRecurso.LIBRO, "DEVOLUCION")
    prestamo = crear_prestamo(
        db_session,
        recurso_id=recurso.id,
        prestatario_id=prestatario.id,
        registrado_por_id=custodio.id,
        tipo_prestamo=TipoPrestamo.SIMPLE,
        modalidad_uso=ModalidadUso.EN_SITIO,
        ahora=AHORA_LABORAL,
    )

    devuelto = registrar_devolucion(db_session, prestamo_id=prestamo.id)

    assert devuelto.estado == EstadoPrestamo.DEVUELTO
    assert recurso.estado == EstadoRecurso.DISPONIBLE
    # Una devolución normal no debe dejar marcas de incidencia para RF6.
    assert devuelto.danado is False
    assert devuelto.perdido is False


def test_devolucion_danada_pone_el_recurso_en_mantenimiento(db_session):
    prestatario = crear_usuario(db_session, "DANADO")
    custodio = crear_usuario(db_session, "CUSTODIODAN")
    recurso = crear_recurso(db_session, TipoRecurso.LIBRO, "DANADO")
    prestamo = crear_prestamo(
        db_session,
        recurso_id=recurso.id,
        prestatario_id=prestatario.id,
        registrado_por_id=custodio.id,
        tipo_prestamo=TipoPrestamo.SIMPLE,
        modalidad_uso=ModalidadUso.EN_SITIO,
        ahora=AHORA_LABORAL,
    )

    devuelto = registrar_devolucion(db_session, prestamo_id=prestamo.id, danado=True)

    # A diferencia de uno perdido, uno dañado puede volver tras revisión: no se
    # da de baja, solo queda fuera de disponibilidad hasta que el custodio lo vea.
    assert recurso.estado == EstadoRecurso.MANTENIMIENTO
    # Persistido en el préstamo (y no solo usado para decidir el estado del
    # recurso): es lo que RF6 necesita para reportar el historial de daños.
    assert devuelto.danado is True
    assert devuelto.perdido is False


def test_devolucion_perdida_marca_el_prestamo_y_da_de_baja_el_recurso(db_session):
    prestatario = crear_usuario(db_session, "PERDIDO")
    custodio = crear_usuario(db_session, "CUSTODIOPER")
    recurso = crear_recurso(db_session, TipoRecurso.LIBRO, "PERDIDO")
    prestamo = crear_prestamo(
        db_session,
        recurso_id=recurso.id,
        prestatario_id=prestatario.id,
        registrado_por_id=custodio.id,
        tipo_prestamo=TipoPrestamo.SIMPLE,
        modalidad_uso=ModalidadUso.EN_SITIO,
        ahora=AHORA_LABORAL,
    )

    devuelto = registrar_devolucion(db_session, prestamo_id=prestamo.id, perdido=True)

    assert recurso.estado == EstadoRecurso.BAJA
    assert devuelto.perdido is True
    assert devuelto.danado is False


def test_no_permite_que_el_custodio_se_registre_a_si_mismo(db_session):
    usuario = crear_usuario(db_session, "MISMO")
    recurso = crear_recurso(db_session, TipoRecurso.LIBRO, "MISMO")

    with pytest.raises(ConflictoPrestamo, match="no puede ser el prestatario"):
        crear_prestamo(
            db_session,
            recurso_id=recurso.id,
            prestatario_id=usuario.id,
            registrado_por_id=usuario.id,
            tipo_prestamo=TipoPrestamo.SIMPLE,
            modalidad_uso=ModalidadUso.EN_SITIO,
            ahora=AHORA_LABORAL,
        )


def test_prestamo_excepcional_exige_retiro_temporal(db_session):
    prestatario = crear_usuario(db_session, "EXCEPCIONAL")
    custodio = crear_usuario(db_session, "CUSTODIOEX")
    custodio.roles.append(Rol.ADMINISTRADOR_SISTEMA)
    db_session.commit()
    recurso = crear_recurso(db_session, TipoRecurso.ACADEMICO, "EXCEPCIONAL")

    with pytest.raises(ConflictoPrestamo, match="RETIRO_TEMPORAL"):
        crear_prestamo(
            db_session,
            recurso_id=recurso.id,
            prestatario_id=prestatario.id,
            registrado_por_id=custodio.id,
            tipo_prestamo=TipoPrestamo.EXCEPCIONAL,
            modalidad_uso=ModalidadUso.EN_SITIO,
            fecha_limite=datetime.now(timezone.utc) + timedelta(days=2),
            ahora=AHORA_LABORAL,
        )


# --- RF4: POR_CURSO/EXCEPCIONAL deben venir de una solicitud aprobada ----------


def test_prestamo_por_curso_sin_solicitud_exige_administrador(db_session):
    prestatario = crear_usuario(db_session, "RF4-POC-USR")
    custodio = crear_usuario(db_session, "RF4-POC-REG")
    recurso = crear_recurso(db_session, TipoRecurso.ACADEMICO, "RF4-POC")

    with pytest.raises(PermisoPrestamo, match="ADMINISTRADOR_SISTEMA"):
        crear_prestamo(
            db_session,
            recurso_id=recurso.id,
            prestatario_id=prestatario.id,
            registrado_por_id=custodio.id,
            tipo_prestamo=TipoPrestamo.POR_CURSO,
            modalidad_uso=ModalidadUso.EN_SITIO,
            ahora=AHORA_LABORAL,
        )
    assert recurso.estado == EstadoRecurso.DISPONIBLE


def test_prestamo_excepcional_sin_solicitud_lo_registra_el_administrador(db_session):
    prestatario = crear_usuario(db_session, "RF4-EXC-USR")
    admin = crear_usuario(db_session, "RF4-EXC-ADMIN")
    admin.roles.append(Rol.ADMINISTRADOR_SISTEMA)
    db_session.commit()
    recurso = crear_recurso(db_session, TipoRecurso.ACADEMICO, "RF4-EXC")

    prestamo = crear_prestamo(
        db_session,
        recurso_id=recurso.id,
        prestatario_id=prestatario.id,
        registrado_por_id=admin.id,
        tipo_prestamo=TipoPrestamo.EXCEPCIONAL,
        modalidad_uso=ModalidadUso.RETIRO_TEMPORAL,
        ahora=AHORA_LABORAL,
    )

    assert prestamo.estado == EstadoPrestamo.ACTIVO
    assert recurso.estado == EstadoRecurso.PRESTADO


# --- Horario de atención (sábado/domingo, 8:00-19:00) -------------------------


@pytest.mark.parametrize(
    "ahora",
    [
        datetime(2026, 6, 13, 10, 0, tzinfo=ZONA_LIMA),  # sábado
        datetime(2026, 6, 14, 10, 0, tzinfo=ZONA_LIMA),  # domingo
        datetime(2026, 6, 9, 7, 59, tzinfo=ZONA_LIMA),  # martes, antes de abrir
        datetime(2026, 6, 9, 19, 0, tzinfo=ZONA_LIMA),  # martes, justo al cerrar
    ],
)
def test_crear_prestamo_fuera_de_horario_laboral_es_rechazado(db_session, ahora):
    prestatario = crear_usuario(db_session, f"HORARIO-USR-{ahora.hour}{ahora.day}")
    custodio = crear_usuario(db_session, f"HORARIO-REG-{ahora.hour}{ahora.day}")
    recurso = crear_recurso(db_session, TipoRecurso.LIBRO, f"HOR-{ahora.hour}{ahora.day}")

    with pytest.raises(ConflictoPrestamo, match="Centro de Estudiantes"):
        crear_prestamo(
            db_session,
            recurso_id=recurso.id,
            prestatario_id=prestatario.id,
            registrado_por_id=custodio.id,
            tipo_prestamo=TipoPrestamo.SIMPLE,
            modalidad_uso=ModalidadUso.EN_SITIO,
            ahora=ahora,
        )
    # El recurso no debe quedar marcado como prestado si la entrega se rechazó.
    assert recurso.estado == EstadoRecurso.DISPONIBLE


# --- fecha_limite nunca cae sábado/domingo -------------------------------------


def test_fecha_limite_por_curso_corre_a_lunes_si_cae_sabado(db_session):
    # Viernes 2026-06-12 + 1 día = sábado 2026-06-13 -> debe correr al lunes 15.
    viernes = datetime(2026, 6, 12, 10, 0, tzinfo=ZONA_LIMA)
    prestatario = crear_usuario(db_session, "LIMITE-POC-USR")
    custodio = crear_usuario(db_session, "LIMITE-POC-REG")
    custodio.roles.append(Rol.ADMINISTRADOR_SISTEMA)
    db_session.commit()
    recurso = crear_recurso(db_session, TipoRecurso.ACADEMICO, "LIMITE-POC")

    prestamo = crear_prestamo(
        db_session,
        recurso_id=recurso.id,
        prestatario_id=prestatario.id,
        registrado_por_id=custodio.id,
        tipo_prestamo=TipoPrestamo.POR_CURSO,
        modalidad_uso=ModalidadUso.EN_SITIO,
        ahora=viernes,
    )

    assert prestamo.fecha_limite.date() == datetime(2026, 6, 15).date()
    assert prestamo.fecha_limite.weekday() == 0  # lunes
    assert prestamo.fecha_limite.time() == viernes.timetz().replace(tzinfo=None)


def test_fecha_limite_excepcional_corre_a_lunes_si_cae_sabado(db_session):
    # Miércoles 2026-06-10 + 3 días = sábado 2026-06-13 -> debe correr al lunes 15.
    miercoles = datetime(2026, 6, 10, 14, 0, tzinfo=ZONA_LIMA)
    prestatario = crear_usuario(db_session, "LIMITE-EXC-USR")
    custodio = crear_usuario(db_session, "LIMITE-EXC-REG")
    custodio.roles.append(Rol.ADMINISTRADOR_SISTEMA)
    db_session.commit()
    recurso = crear_recurso(db_session, TipoRecurso.ACADEMICO, "LIMITE-EXC")

    prestamo = crear_prestamo(
        db_session,
        recurso_id=recurso.id,
        prestatario_id=prestatario.id,
        registrado_por_id=custodio.id,
        tipo_prestamo=TipoPrestamo.EXCEPCIONAL,
        modalidad_uso=ModalidadUso.RETIRO_TEMPORAL,
        ahora=miercoles,
    )

    assert prestamo.fecha_limite.date() == datetime(2026, 6, 15).date()
    assert prestamo.fecha_limite.weekday() == 0  # lunes


def test_fecha_limite_explicita_en_fin_de_semana_es_rechazada(db_session):
    # A diferencia de la fecha calculada automáticamente (que se corre al
    # lunes), una fecha_limite explícita se rechaza: es un valor que puso una
    # persona a propósito, no algo para corregir en silencio.
    prestatario = crear_usuario(db_session, "LIMITE-FDS-USR")
    custodio = crear_usuario(db_session, "LIMITE-FDS-REG")
    recurso = crear_recurso(db_session, TipoRecurso.LIBRO, "LIMITE-FDS")
    sabado = datetime(2026, 6, 13, 10, 0, tzinfo=ZONA_LIMA)

    with pytest.raises(ConflictoPrestamo, match="sábados ni domingos"):
        crear_prestamo(
            db_session,
            recurso_id=recurso.id,
            prestatario_id=prestatario.id,
            registrado_por_id=custodio.id,
            tipo_prestamo=TipoPrestamo.SIMPLE,
            modalidad_uso=ModalidadUso.EN_SITIO,
            fecha_limite=sabado,
            ahora=AHORA_LABORAL,
        )
    assert recurso.estado == EstadoRecurso.DISPONIBLE


def test_fecha_limite_libro_simple_nunca_necesita_correccion(db_session):
    # +7 días siempre cae el mismo día de semana que la entrega (lun-vie), así
    # que nunca debería necesitar correrse.
    martes = datetime(2026, 6, 9, 10, 0, tzinfo=ZONA_LIMA)
    prestatario = crear_usuario(db_session, "LIMITE-LIB-USR")
    custodio = crear_usuario(db_session, "LIMITE-LIB-REG")
    recurso = crear_recurso(db_session, TipoRecurso.LIBRO, "LIMITE-LIB")

    prestamo = crear_prestamo(
        db_session,
        recurso_id=recurso.id,
        prestatario_id=prestatario.id,
        registrado_por_id=custodio.id,
        tipo_prestamo=TipoPrestamo.SIMPLE,
        modalidad_uso=ModalidadUso.EN_SITIO,
        ahora=martes,
    )

    assert prestamo.fecha_limite.weekday() == martes.weekday()


# --- Puente Reserva -> Prestamo -------------------------------------------------


def test_crear_prestamo_con_reserva_confirmada_la_marca_atendida(db_session):
    prestatario = crear_usuario(db_session, "RESERVA-OK")
    custodio = crear_usuario(db_session, "RESERVA-OK-CUST")
    custodio.roles.append(Rol.CUSTODIO_CE)
    db_session.commit()
    # PRESTADO: crear_reserva exige que el recurso no esté disponible; se
    # simula que el titular anterior ya lo devolvió antes de canjear la
    # reserva, igual que pasaría en el flujo real.
    recurso = crear_recurso(
        db_session, TipoRecurso.LIBRO, "RESERVA-OK", estado=EstadoRecurso.PRESTADO
    )
    reserva = crear_reserva(
        db_session,
        usuario_id=prestatario.id,
        recurso_id=recurso.id,
        fecha=_fecha_futura_lima(),
        franja="10:00-12:00",
    )
    recurso.estado = EstadoRecurso.DISPONIBLE
    db_session.commit()
    confirmar_reserva(db_session, reserva_id=reserva.id, custodio_id=custodio.id)

    prestamo = crear_prestamo(
        db_session,
        recurso_id=recurso.id,
        prestatario_id=prestatario.id,
        registrado_por_id=custodio.id,
        tipo_prestamo=TipoPrestamo.SIMPLE,
        modalidad_uso=ModalidadUso.EN_SITIO,
        reserva_id=reserva.id,
        ahora=AHORA_LABORAL,
    )

    assert prestamo.reserva_id == reserva.id
    db_session.refresh(reserva)
    assert reserva.estado == EstadoReserva.ATENDIDA


def test_crear_prestamo_rechaza_reserva_no_confirmada(db_session):
    prestatario = crear_usuario(db_session, "RESERVA-PEND")
    custodio = crear_usuario(db_session, "RESERVA-PEND-CUST")
    recurso = crear_recurso(
        db_session, TipoRecurso.LIBRO, "RESERVA-PEND", estado=EstadoRecurso.PRESTADO
    )
    reserva = crear_reserva(
        db_session,
        usuario_id=prestatario.id,
        recurso_id=recurso.id,
        fecha=_fecha_futura_lima(),
        franja="10:00-12:00",
    )
    recurso.estado = EstadoRecurso.DISPONIBLE
    db_session.commit()

    with pytest.raises(ConflictoPrestamo, match="no está confirmada"):
        crear_prestamo(
            db_session,
            recurso_id=recurso.id,
            prestatario_id=prestatario.id,
            registrado_por_id=custodio.id,
            tipo_prestamo=TipoPrestamo.SIMPLE,
            modalidad_uso=ModalidadUso.EN_SITIO,
            reserva_id=reserva.id,
            ahora=AHORA_LABORAL,
        )


def test_crear_prestamo_rechaza_reserva_confirmada_pero_ya_vencida(db_session):
    # El vencimiento de reservas es perezoso (reserva_service lo evalúa al
    # listar/crear/confirmar): simula que nadie lo disparó todavía, así que la
    # reserva sigue CONFIRMADA en la base aunque su plazo de recogida ya pasó.
    prestatario = crear_usuario(db_session, "RESERVA-VENCIDA")
    custodio = crear_usuario(db_session, "RESERVA-VENCIDA-CUST")
    custodio.roles.append(Rol.CUSTODIO_CE)
    db_session.commit()
    recurso = crear_recurso(
        db_session, TipoRecurso.LIBRO, "RESERVA-VENCIDA", estado=EstadoRecurso.PRESTADO
    )
    reserva = crear_reserva(
        db_session,
        usuario_id=prestatario.id,
        recurso_id=recurso.id,
        fecha=_fecha_futura_lima(),
        franja="10:00-12:00",
    )
    recurso.estado = EstadoRecurso.DISPONIBLE
    db_session.commit()
    confirmar_reserva(db_session, reserva_id=reserva.id, custodio_id=custodio.id)
    reserva.fecha_limite_recogida = AHORA_LABORAL.astimezone(timezone.utc) - timedelta(hours=1)
    db_session.commit()

    with pytest.raises(ConflictoPrestamo, match="venció"):
        crear_prestamo(
            db_session,
            recurso_id=recurso.id,
            prestatario_id=prestatario.id,
            registrado_por_id=custodio.id,
            tipo_prestamo=TipoPrestamo.SIMPLE,
            modalidad_uso=ModalidadUso.EN_SITIO,
            reserva_id=reserva.id,
            ahora=AHORA_LABORAL,
        )
    assert recurso.estado == EstadoRecurso.DISPONIBLE


def test_crear_prestamo_rechaza_reserva_de_otro_usuario(db_session):
    dueno_reserva = crear_usuario(db_session, "RESERVA-OTRO")
    otro_prestatario = crear_usuario(db_session, "RESERVA-OTRO-2")
    custodio = crear_usuario(db_session, "RESERVA-OTRO-CUST")
    custodio.roles.append(Rol.CUSTODIO_CE)
    db_session.commit()
    recurso = crear_recurso(
        db_session, TipoRecurso.LIBRO, "RESERVA-OTRO", estado=EstadoRecurso.PRESTADO
    )
    reserva = crear_reserva(
        db_session,
        usuario_id=dueno_reserva.id,
        recurso_id=recurso.id,
        fecha=_fecha_futura_lima(),
        franja="10:00-12:00",
    )
    recurso.estado = EstadoRecurso.DISPONIBLE
    db_session.commit()
    confirmar_reserva(db_session, reserva_id=reserva.id, custodio_id=custodio.id)

    with pytest.raises(ConflictoPrestamo, match="no está confirmada"):
        crear_prestamo(
            db_session,
            recurso_id=recurso.id,
            prestatario_id=otro_prestatario.id,
            registrado_por_id=custodio.id,
            tipo_prestamo=TipoPrestamo.SIMPLE,
            modalidad_uso=ModalidadUso.EN_SITIO,
            reserva_id=reserva.id,
            ahora=AHORA_LABORAL,
        )
