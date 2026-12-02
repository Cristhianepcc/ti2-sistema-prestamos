from datetime import datetime, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import get_db
from app.models import EstadoRecurso, Rol, TipoRecurso
from app.routers.reserva import router as reserva_router
from app.security import create_access_token
from app.services.invariantes import ZONA_LIMA
from .helpers import crear_recurso, crear_usuario


def _fecha_futura_lima():
    """Mañana en hora Lima, saltando sábado/domingo (mismo criterio que
    reserva_service.validar_fecha_franja, que valida contra la hora real)."""
    fecha = datetime.now(ZONA_LIMA).date() + timedelta(days=1)
    while fecha.weekday() >= 5:
        fecha += timedelta(days=1)
    return fecha


def cliente(db_session, actor=None):
    app = FastAPI()
    app.include_router(reserva_router, prefix="/api")

    def reemplazar_db():
        yield db_session

    app.dependency_overrides[get_db] = reemplazar_db
    headers = {}
    if actor is not None:
        token = create_access_token(subject=str(actor.id), roles=[])
        headers["Authorization"] = f"Bearer {token}"
    return TestClient(app, headers=headers)


def crear_actor(db_session, sufijo, *roles):
    usuario = crear_usuario(db_session, sufijo)
    usuario.roles.extend(roles)
    db_session.commit()
    return usuario


def _crear_reserva_vigente(db_session, usuario):
    """Crea, vía la API de otro usuario de prueba, una reserva PENDIENTE sobre
    un recurso prestado (no disponible, como exige POST /reservas)."""
    recurso = crear_recurso(
        db_session, TipoRecurso.LIBRO, f"API-{usuario.id}", estado=EstadoRecurso.PRESTADO
    )
    respuesta = cliente(db_session, usuario).post(
        "/api/reservas",
        json={
            "recurso_id": recurso.id,
            "fecha": _fecha_futura_lima().isoformat(),
            "franja": "10:00-12:00",
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    return recurso, respuesta.json()


def test_confirmar_reserva_exige_autenticacion_y_rol_de_custodio(db_session):
    usuario = crear_actor(db_session, "API-RES-CONF")
    _, reserva = _crear_reserva_vigente(db_session, usuario)

    sin_sesion = cliente(db_session)
    assert sin_sesion.post(f"/api/reservas/{reserva['id']}/confirmar").status_code == 401

    sin_rol = cliente(db_session, usuario)
    assert sin_rol.post(f"/api/reservas/{reserva['id']}/confirmar").status_code == 403


def test_confirmar_reserva_exitosa_y_rechaza_repetirla(db_session):
    usuario = crear_actor(db_session, "API-RES-CONF2")
    custodio = crear_actor(db_session, "API-RES-CONF2-CUST", Rol.CUSTODIO_CE)
    _, reserva = _crear_reserva_vigente(db_session, usuario)

    autenticado = cliente(db_session, custodio)
    confirmada = autenticado.post(f"/api/reservas/{reserva['id']}/confirmar")
    assert confirmada.status_code == 200
    assert confirmada.json()["estado"] == "CONFIRMADA"

    # Ya no está PENDIENTE: confirmarla otra vez es un conflicto, no un éxito.
    assert autenticado.post(f"/api/reservas/{reserva['id']}/confirmar").status_code == 409


def test_confirmar_reserva_404_si_no_existe(db_session):
    custodio = crear_actor(db_session, "API-RES-404", Rol.CUSTODIO_CE)
    assert cliente(db_session, custodio).post("/api/reservas/99999/confirmar").status_code == 404


def test_listar_cola_por_recurso_exige_rol_de_custodio(db_session):
    usuario = crear_actor(db_session, "API-RES-COLA")
    custodio = crear_actor(db_session, "API-RES-COLA-CUST", Rol.CUSTODIO_CE)
    recurso, _ = _crear_reserva_vigente(db_session, usuario)

    sin_rol = cliente(db_session, usuario).get(f"/api/reservas?recurso_id={recurso.id}")
    assert sin_rol.status_code == 403

    con_rol = cliente(db_session, custodio).get(f"/api/reservas?recurso_id={recurso.id}")
    assert con_rol.status_code == 200
    assert len(con_rol.json()) == 1


def test_listar_reservas_sin_mias_ni_rol_es_403(db_session):
    usuario = crear_actor(db_session, "API-RES-SINFILTRO")
    assert cliente(db_session, usuario).get("/api/reservas").status_code == 403
