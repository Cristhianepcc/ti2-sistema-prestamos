"""Carga de datos de ejemplo para la demo (issue #3).

Crea un usuario por cada rol y un catálogo variado (libros, implementos deportivos
y académicos) en distintos estados, para que el frontend tenga qué mostrar.

Es **idempotente**: se puede correr las veces que haga falta, porque solo inserta
lo que falta (compara por `codigo`/`email`). No actualiza lo ya existente.

Uso:
    python -m app.seeds            # inserta lo que falte
    python -m app.seeds --reset    # borra usuarios y recursos, y vuelve a insertar

Con Docker:
    docker compose exec api python -m app.seeds
"""
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .database import SessionLocal, init_db
from .models import (
    EstadoSolicitud,
    EstadoRecurso,
    EstadoReserva,
    Garantia,
    Gestor,
    ImplementoAcademico,
    ImplementoDeportivo,
    Libro,
    ModalidadUso,
    Prestamo,
    Recurso,
    Reserva,
    Rol,
    TipoNotificacion,
    TipoSolicitud,
    Solicitud,
    Notificacion,
    Usuario,
    UsuarioRol,
)
from .security import hash_password
from .services.prestamo_service import registrar_devolucion
from .services.solicitud_service import aceptar_solicitud, crear_solicitud

#: Contraseña de todos los usuarios de ejemplo. Solo para desarrollo y la demo.
PASSWORD_DEMO = "prestamos123"

#: Un usuario por rol (el último tiene dos, para probar la relación N–N y las
#: dependencias de rol del issue #4). No tocar los emails: las solicitudes y
#: préstamos de ejemplo más abajo los referencian directamente.
USUARIOS = [
    ("20200001", "Diego Ramírez Cusi", "diego@unsa.edu.pe", [Rol.ESTUDIANTE]),
    ("20200002", "Lucía Mamani Torres", "lucia@unsa.edu.pe", [Rol.DOCENTE]),
    ("20200003", "Pedro Huamán Salas", "pedro@unsa.edu.pe", [Rol.CUSTODIO_CE]),
    ("20200004", "Rosa Ccama Apaza", "rosa@unsa.edu.pe", [Rol.CUSTODIO_INFRA]),
    ("20200006", "Iván Choque Flores", "ivan@unsa.edu.pe", [Rol.ADMINISTRADOR_SISTEMA]),
    ("20200007", "Marta Quispe León", "marta@unsa.edu.pe", [Rol.DOCENTE, Rol.CUSTODIO_CE]),
]

#: Personal adicional para llegar al mínimo pedido para la demo (>=5 docentes,
#: >=2 administradores) sin renombrar los usuarios de arriba. Emails
#: inventados con la convención nombre.apellido@unsa.edu.pe (no se recibieron
#: correos reales).
PERSONAL_EXTRA = [
    # Docentes
    ("20200012", "Yuber Elmer Velazco Paredes", "yuber.velazco@unsa.edu.pe", [Rol.DOCENTE]),
    ("20200013", "Álvaro Henry Mamani Aliaga", "alvaro.mamani@unsa.edu.pe", [Rol.DOCENTE]),
    ("20200014", "Yessenia Deysi Yari Ramos", "yessenia.yari@unsa.edu.pe", [Rol.DOCENTE]),
    ("20200015", "Edgar Sarmiento Calisaya", "edgar.sarmiento@unsa.edu.pe", [Rol.DOCENTE]),
    ("20200016", "Roxana Flores Quispe", "roxana.flores@unsa.edu.pe", [Rol.DOCENTE]),
    # Custodios de Infraestructura (solo nombre de pila: sin apellido conocido)
    ("20200017", "Daniela", "daniela@unsa.edu.pe", [Rol.CUSTODIO_INFRA]),
    ("20200018", "Helmit", "helmit@unsa.edu.pe", [Rol.CUSTODIO_INFRA]),
    # Dirección / administración de sistemas
    ("20200019", "Raquel", "raquel@unsa.edu.pe", [Rol.ADMINISTRADOR_SISTEMA]),
    ("20200020", "Juan Carlos Gutiérrez Cáceres", "juan.gutierrez@unsa.edu.pe", [Rol.ADMINISTRADOR_SISTEMA]),
]

#: Roster completo de alumnos de la clase (requisito: "todos los alumnos de
#: la clase registrados"). Emails inventados con la convención
#: nombre.apellido-paterno@unsa.edu.pe (no se recibieron correos reales).
#: Formato: (codigo, nombres, email).
ALUMNOS_CLASE: list[tuple[str, str, str]] = [
    ("20200021", "Jesus Alberto Alfaro Buiza", "jesus.alfaro@unsa.edu.pe"),
    ("20200022", "Marco Antonio Armendariz Paredes", "marco.armendariz@unsa.edu.pe"),
    ("20200023", "Albert Gussepe Blanco Cana", "albert.blanco@unsa.edu.pe"),
    ("20200024", "Karina Paola Calcina Chuquipalla", "karina.calcina@unsa.edu.pe"),
    ("20200025", "Diego Canqui Ecos", "diego.canqui@unsa.edu.pe"),
    ("20200026", "Anderson Samuel Carpio Chura", "anderson.carpio@unsa.edu.pe"),
    ("20200027", "Moises Robert Ccaso Idme", "moises.ccaso@unsa.edu.pe"),
    ("20200028", "Elyud Edgar Chayña Calcina", "elyud.chayna@unsa.edu.pe"),
    ("20200029", "Luis Antonio Chipana Chura", "luis.chipana@unsa.edu.pe"),
    ("20200030", "Aldair Daniel Condori Ataucuri", "aldair.condori@unsa.edu.pe"),
    ("20200031", "Stephano Gian Pierre Delgado Chavez", "stephano.delgado@unsa.edu.pe"),
    ("20200032", "Mauricio Alejandro Farfan Huayta", "mauricio.farfan@unsa.edu.pe"),
    ("20200033", "Fernando Antonio Gama Llicahua", "fernando.gama@unsa.edu.pe"),
    ("20200034", "Carlos Enrique Gutierrez Castilla", "carlos.gutierrez@unsa.edu.pe"),
    ("20200035", "Johan Diego Huamani Sabina", "johan.huamani@unsa.edu.pe"),
    ("20200036", "Estrella de Jesús Emilia Fabiana Huarsaya Márquez", "estrella.huarsaya@unsa.edu.pe"),
    ("20200037", "Lizzy Arlette Huayhua Perez", "lizzy.huayhua@unsa.edu.pe"),
    ("20200038", "Roid Niro Huaylla Guzman", "roid.huaylla@unsa.edu.pe"),
    ("20200039", "Daysi Jara Arisaca", "daysi.jara@unsa.edu.pe"),
    ("20200040", "Hellen Grace Juan de Dios Delgado", "hellen.dios@unsa.edu.pe"),
    ("20200041", "Natalie Marleny Lazo Paxi", "natalie.lazo@unsa.edu.pe"),
    ("20200042", "Fernando Enrique Llosa Manchego", "fernando.llosa@unsa.edu.pe"),
    ("20200043", "Mariana Valery Luis Jimenez", "mariana.luis@unsa.edu.pe"),
    ("20200044", "Diego de Alessandro Mamani Salazar", "diego.mamani@unsa.edu.pe"),
    ("20200045", "Luis Fernando Morales Tacca", "luis.morales@unsa.edu.pe"),
    ("20200046", "Neill Elverth Olazabal Chavez", "neill.olazabal@unsa.edu.pe"),
    ("20200047", "Alvaro Johan Panibra Choctaya", "alvaro.panibra@unsa.edu.pe"),
    ("20200048", "Javier Alonzo Peñalva Humire", "javier.penalva@unsa.edu.pe"),
    ("20200049", "Jesus Gustavo Perez Villasante", "jesus.perez@unsa.edu.pe"),
    ("20200050", "Juan Carlos Postigo Cabana", "juan.postigo@unsa.edu.pe"),
    ("20200051", "Claudia Roxana Quisocala Cruz", "claudia.quisocala@unsa.edu.pe"),
    ("20200052", "Sharmely Yesenia Quispe Chavez", "sharmely.quispe@unsa.edu.pe"),
    ("20200053", "David Augusto Quispe Lloccallasi", "david.quispe@unsa.edu.pe"),
    ("20200054", "Angelo Josue Quispe Suarez", "angelo.quispe@unsa.edu.pe"),
    ("20200055", "Job Lorenzo Quispe Torrez", "job.quispe@unsa.edu.pe"),
    ("20200056", "Luis Enrique Ramos Chambi", "luis.ramos@unsa.edu.pe"),
    ("20200057", "Rodrigo Abraham Ramos Mamani", "rodrigo.ramos@unsa.edu.pe"),
    ("20200058", "Omar Joaquin Rivera Olivera", "omar.rivera@unsa.edu.pe"),
    ("20200059", "Edu Andre Sucari Ccansaya", "edu.sucari@unsa.edu.pe"),
    ("20200060", "Lizeth Angelica Tito Vilca", "lizeth.tito@unsa.edu.pe"),
    ("20200061", "Jhair Alejandro Torres Chavez", "jhair.torres@unsa.edu.pe"),
    ("20200062", "Micaela Belen Uribe Zuñiga", "micaela.uribe@unsa.edu.pe"),
    ("20200063", "Ronald Reynaldo Valdez Agüero", "ronald.valdez@unsa.edu.pe"),
    ("20200064", "Diego Mauricio Villanueva Flores", "diego.villanueva@unsa.edu.pe"),
    ("20200065", "Marving Alonzo Zamata Huaracha", "marving.zamata@unsa.edu.pe"),
    ("20200066", "Eduardo Josue Zela Quispe", "eduardo.zela@unsa.edu.pe"),
]


def _todos_los_usuarios() -> list[tuple[str, str, str, list[Rol]]]:
    alumnos = [(codigo, nombres, email, [Rol.ESTUDIANTE]) for codigo, nombres, email in ALUMNOS_CLASE]
    return USUARIOS + PERSONAL_EXTRA + alumnos


def _recursos() -> list[Recurso]:
    """Catálogo de ejemplo.

    Los estados están variados a propósito para que la pantalla de catálogo (#10)
    muestre los cuatro casos y no solo DISPONIBLE.
    """
    return [
        # Libros — Centro de Estudiantes
        Libro(
            codigo="LIB-001", nombre="Clean Code",
            descripcion="Manual de estilo y buenas prácticas de programación",
            ubicacion="Estante B-2", gestor=Gestor.CENTRO_ESTUDIANTES,
            estado=EstadoRecurso.DISPONIBLE,
            isbn="9780132350884", autor="Robert C. Martin", categoria="Software",
        ),
        Libro(
            codigo="LIB-002", nombre="Introduction to Algorithms",
            descripcion="Algoritmos y estructuras de datos (CLRS)",
            ubicacion="Estante B-3", gestor=Gestor.CENTRO_ESTUDIANTES,
            estado=EstadoRecurso.DISPONIBLE,
            isbn="9780262046305", autor="Thomas H. Cormen", categoria="Algoritmos",
        ),
        Libro(
            codigo="LIB-003", nombre="Ingeniería de Software",
            descripcion="Texto base del curso de Ingeniería de Software",
            ubicacion="Estante A-1", gestor=Gestor.CENTRO_ESTUDIANTES,
            estado=EstadoRecurso.DISPONIBLE,
            isbn="9786073238885", autor="Ian Sommerville", categoria="Ingeniería",
        ),
        Libro(
            codigo="LIB-004", nombre="Fundamentos de Bases de Datos",
            descripcion="Modelo relacional, SQL y diseño de esquemas",
            ubicacion="Estante A-4", gestor=Gestor.CENTRO_ESTUDIANTES,
            estado=EstadoRecurso.DISPONIBLE,
            isbn="9788448190330", autor="Abraham Silberschatz", categoria="Bases de datos",
        ),
        Libro(
            codigo="LIB-005", nombre="Patrones de Diseño",
            descripcion="Catálogo de patrones de diseño orientado a objetos (GoF)",
            ubicacion="Estante B-4", gestor=Gestor.CENTRO_ESTUDIANTES,
            estado=EstadoRecurso.DISPONIBLE,
            isbn="9780201633610", autor="Erich Gamma", categoria="Software",
        ),
        Libro(
            codigo="LIB-006", nombre="Refactoring",
            descripcion="Mejora del diseño de código ya existente",
            ubicacion="Estante B-5", gestor=Gestor.CENTRO_ESTUDIANTES,
            estado=EstadoRecurso.DISPONIBLE,
            isbn="9780134757599", autor="Martin Fowler", categoria="Software",
        ),
        # Implementos deportivos — Centro de Estudiantes
        ImplementoDeportivo(
            codigo="DEP-001", nombre="Balón de fútbol",
            descripcion="Balón n.º 5 para cancha de grass sintético",
            ubicacion="Depósito CE", gestor=Gestor.CENTRO_ESTUDIANTES,
            estado=EstadoRecurso.DISPONIBLE, tipo_deportivo="Fútbol",
        ),
        ImplementoDeportivo(
            codigo="DEP-002", nombre="Balón de vóley",
            descripcion="Balón oficial de vóley",
            ubicacion="Depósito CE", gestor=Gestor.CENTRO_ESTUDIANTES,
            estado=EstadoRecurso.DISPONIBLE, tipo_deportivo="Vóley",
        ),
        ImplementoDeportivo(
            codigo="DEP-003", nombre="Juego de ajedrez",
            descripcion="Tablero y piezas completas",
            ubicacion="Sala de estudiantes", gestor=Gestor.CENTRO_ESTUDIANTES,
            estado=EstadoRecurso.MANTENIMIENTO, tipo_deportivo="Ajedrez",
        ),
        ImplementoDeportivo(
            codigo="DEP-004", nombre="Red de vóley",
            descripcion="Dada de baja: se reportó perdida en una devolución anterior",
            ubicacion="Depósito CE", gestor=Gestor.CENTRO_ESTUDIANTES,
            estado=EstadoRecurso.BAJA, tipo_deportivo="Vóley",
        ),
        ImplementoDeportivo(
            codigo="DEP-005", nombre="Paleta de ping pong",
            descripcion="Par de paletas con pelota",
            ubicacion="Depósito CE", gestor=Gestor.CENTRO_ESTUDIANTES,
            estado=EstadoRecurso.DISPONIBLE, tipo_deportivo="Ping pong",
        ),
        # Implementos académicos — Infraestructura
        ImplementoAcademico(
            codigo="ACA-001", nombre="Proyector Epson X05",
            descripcion="Proyector portátil con cable HDMI",
            ubicacion="Oficina de Infraestructura", gestor=Gestor.INFRAESTRUCTURA,
            estado=EstadoRecurso.DISPONIBLE,
            codigo_patrimonial="PAT-9981", requiere_aval=True,
        ),
        ImplementoAcademico(
            codigo="ACA-002", nombre="Laptop Lenovo ThinkPad",
            descripcion="Laptop para laboratorio, uso en sitio",
            ubicacion="Laboratorio 2", gestor=Gestor.INFRAESTRUCTURA,
            estado=EstadoRecurso.DISPONIBLE,
            codigo_patrimonial="PAT-1042", requiere_aval=True,
        ),
        ImplementoAcademico(
            codigo="ACA-003", nombre="Kit Arduino UNO",
            descripcion="Placa, sensores y protoboard para prácticas",
            ubicacion="Laboratorio 1", gestor=Gestor.INFRAESTRUCTURA,
            estado=EstadoRecurso.DISPONIBLE,
            codigo_patrimonial="PAT-2210", requiere_aval=False,
        ),
        # --- Relleno para llegar al mínimo de 20 artículos en catálogo ---
        Libro(
            codigo="LIB-007", nombre="Estructuras de Datos en Java",
            descripcion="Estructuras de datos clásicas con ejemplos en Java",
            ubicacion="Estante A-2", gestor=Gestor.CENTRO_ESTUDIANTES,
            estado=EstadoRecurso.DISPONIBLE,
            isbn="9780133976899", autor="Frank M. Carrano", categoria="Algoritmos",
        ),
        Libro(
            codigo="LIB-008", nombre="Redes de Computadoras",
            descripcion="Arquitectura de redes y protocolos TCP/IP",
            ubicacion="Estante A-5", gestor=Gestor.CENTRO_ESTUDIANTES,
            estado=EstadoRecurso.DISPONIBLE,
            isbn="9780132126953", autor="Andrew S. Tanenbaum", categoria="Redes",
        ),
        Libro(
            codigo="LIB-009", nombre="Sistemas Operativos Modernos",
            descripcion="Conceptos de procesos, memoria y sistemas de archivos",
            ubicacion="Estante A-6", gestor=Gestor.CENTRO_ESTUDIANTES,
            estado=EstadoRecurso.DISPONIBLE,
            isbn="9780133591620", autor="Andrew S. Tanenbaum", categoria="Sistemas",
        ),
        ImplementoDeportivo(
            codigo="DEP-006", nombre="Balón de básquet",
            descripcion="Balón oficial de básquet",
            ubicacion="Depósito CE", gestor=Gestor.CENTRO_ESTUDIANTES,
            estado=EstadoRecurso.DISPONIBLE, tipo_deportivo="Básquet",
        ),
        ImplementoDeportivo(
            codigo="DEP-007", nombre="Juego de cartas UNO",
            descripcion="Mazo completo para la sala de estudiantes",
            ubicacion="Sala de estudiantes", gestor=Gestor.CENTRO_ESTUDIANTES,
            estado=EstadoRecurso.DISPONIBLE, tipo_deportivo="Juegos de mesa",
        ),
        ImplementoAcademico(
            codigo="ACA-004", nombre="Cámara web Logitech",
            descripcion="Cámara web USB para videoconferencias",
            ubicacion="Laboratorio 2", gestor=Gestor.INFRAESTRUCTURA,
            estado=EstadoRecurso.DISPONIBLE,
            codigo_patrimonial="PAT-3305", requiere_aval=False,
        ),
        ImplementoAcademico(
            codigo="ACA-005", nombre="Multímetro digital",
            descripcion="Multímetro para prácticas de electrónica",
            ubicacion="Laboratorio 1", gestor=Gestor.INFRAESTRUCTURA,
            estado=EstadoRecurso.DISPONIBLE,
            codigo_patrimonial="PAT-3410", requiere_aval=False,
        ),
    ]


def _sembrar_usuarios(db: Session) -> int:
    existentes = set(db.scalars(select(Usuario.email)))
    nuevos = 0
    for codigo, nombres, email, roles in _todos_los_usuarios():
        if email in existentes:
            continue
        usuario = Usuario(
            codigo=codigo, nombres=nombres, email=email,
            password_hash=hash_password(PASSWORD_DEMO),
        )
        for rol in roles:
            usuario.roles.append(rol)
        db.add(usuario)
        nuevos += 1
    return nuevos


def _sembrar_recursos(db: Session) -> int:
    existentes = set(db.scalars(select(Recurso.codigo)))
    nuevos = 0
    for recurso in _recursos():
        if recurso.codigo in existentes:
            continue
        db.add(recurso)
        nuevos += 1
    return nuevos


def _sembrar_solicitudes(db: Session) -> int:
    """Inserta ejemplos para la bandeja de aprobación y notificaciones."""
    solicitante = db.scalar(select(Usuario).where(Usuario.email == "diego@unsa.edu.pe"))
    docente = db.scalar(select(Usuario).where(Usuario.email == "lucia@unsa.edu.pe"))
    if solicitante is None:
        return 0

    ejemplos = (
        ("LIB-001", TipoSolicitud.SIMPLE, None, EstadoSolicitud.SOLICITADA, None),
        (
            "ACA-003",
            TipoSolicitud.POR_CURSO,
            "Práctica del curso de Arquitectura de Computadores",
            EstadoSolicitud.AVALADA,
            docente.id if docente else None,
        ),
        ("DEP-001", TipoSolicitud.SIMPLE, None, EstadoSolicitud.RECHAZADA, None),
    )
    nuevos = 0
    for codigo, tipo, motivo, estado, avalado_por_id in ejemplos:
        recurso = db.scalar(select(Recurso).where(Recurso.codigo == codigo))
        if recurso is None:
            continue
        existente = db.scalar(
            select(Solicitud.id)
            .where(
                Solicitud.solicitante_id == solicitante.id,
                Solicitud.recurso_id == recurso.id,
                Solicitud.tipo_solicitud == tipo,
            )
            .limit(1)
        )
        if existente is not None:
            continue

        motivo_rechazo = (
            "El recurso no está disponible para la fecha solicitada."
            if estado == EstadoSolicitud.RECHAZADA
            else None
        )
        solicitud = Solicitud(
            solicitante_id=solicitante.id,
            recurso_id=recurso.id,
            tipo_solicitud=tipo,
            motivo=motivo,
            estado=estado,
            avalado_por_id=avalado_por_id,
            motivo_rechazo=motivo_rechazo,
        )
        db.add(solicitud)
        db.flush()
        if estado == EstadoSolicitud.RECHAZADA:
            db.add(
                Notificacion(
                    usuario_id=solicitante.id,
                    solicitud_id=solicitud.id,
                    tipo=TipoNotificacion.SOLICITUD_RECHAZADA,
                    mensaje=(
                        f'Tu solicitud de "{recurso.nombre}" fue rechazada. '
                        f"Motivo: {motivo_rechazo}"
                    ),
                )
            )
        nuevos += 1
    return nuevos


def _sembrar_prestamos(db: Session) -> int:
    """Crea préstamos aceptando solicitudes, sin estados PRESTADO ficticios.

    Variados a propósito (activos, uno ya vencido, uno devuelto a tiempo, uno
    devuelto dañado, uno devuelto perdido y uno devuelto tarde, con y sin
    garantía) para que el reporte de préstamos, el historial de usuario, el
    historial por recurso y las sanciones (RF5/RF6) tengan datos reales que
    mostrar en vez de listas vacías.
    """
    solicitante = db.scalar(select(Usuario).where(Usuario.email == "diego@unsa.edu.pe"))
    solicitante_perdida = db.scalar(
        select(Usuario).where(Usuario.email == "lucia@unsa.edu.pe")
    )
    solicitante_tardio = db.scalar(select(Usuario).where(Usuario.email == "rosa@unsa.edu.pe"))
    custodio = db.scalar(select(Usuario).where(Usuario.email == "pedro@unsa.edu.pe"))
    if (
        solicitante is None
        or solicitante_perdida is None
        or solicitante_tardio is None
        or custodio is None
    ):
        return 0

    # El sembrado representa operaciones de demostración durante horario hábil.
    # No debe depender de la hora real a la que se ejecute `python -m app.seeds`.
    ahora_demo = datetime.now(ZoneInfo("America/Lima")).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    while ahora_demo.weekday() >= 5:
        ahora_demo += timedelta(days=1)
    ahora_demo = ahora_demo.astimezone(timezone.utc)

    # codigo, modalidad, dias hasta el plazo (negativo = ya vencido), garantía,
    # resultado: None = sigue activo; "OK"/"DANADO"/"PERDIDO"/"OK_TARDE" = cómo
    # se devolvió ("OK_TARDE": a tiempo en condición, pero después del plazo —
    # dispara la sanción por retraso igual que una devolución tardía real).
    ejemplos = (
        ("LIB-002", ModalidadUso.RETIRO_TEMPORAL, 2, None, None),
        ("DEP-002", ModalidadUso.EN_SITIO, 1, None, None),
        ("LIB-003", ModalidadUso.RETIRO_TEMPORAL, -5, {"tipo": "DNI", "valor": Decimal("20.00")}, None),
        ("LIB-004", ModalidadUso.RETIRO_TEMPORAL, 7, None, "OK"),
        ("LIB-005", ModalidadUso.RETIRO_TEMPORAL, 7, None, "DANADO"),
        ("DEP-005", ModalidadUso.RETIRO_TEMPORAL, 1, None, "PERDIDO"),
        ("LIB-006", ModalidadUso.RETIRO_TEMPORAL, -3, None, "OK_TARDE"),
        # Relleno para llegar al mínimo de 5 artículos prestados (activos).
        ("LIB-007", ModalidadUso.RETIRO_TEMPORAL, 10, None, None),
        ("DEP-006", ModalidadUso.EN_SITIO, 5, None, None),
    )
    nuevos = 0
    for codigo, modalidad, dias, garantia, resultado in ejemplos:
        # Una persona con sanción activa no puede generar una nueva solicitud.
        # La demo conserva ejemplos separados de daño, pérdida y retraso con
        # solicitantes distintos.
        prestatario = (
            solicitante_perdida
            if resultado == "PERDIDO"
            else solicitante_tardio if resultado == "OK_TARDE" else solicitante
        )
        recurso = db.scalar(select(Recurso).where(Recurso.codigo == codigo))
        if recurso is None:
            continue
        existe = db.scalar(
            select(Prestamo.id)
            .where(Prestamo.recurso_id == recurso.id)
            .limit(1)
        )
        if existe is not None:
            continue
        # Defensivo: en un entorno ya usado a mano (demo, pruebas manuales) el
        # recurso puede estar PRESTADO/RESERVADO sin que haya un Prestamo de
        # ejemplo que lo explique. crear_solicitud fallaría con ConflictoSolicitud;
        # mejor omitir este ejemplo que romper toda la carga de datos.
        if not recurso.disponible:
            continue

        solicitud = db.scalar(
            select(Solicitud).where(
                Solicitud.solicitante_id == prestatario.id,
                Solicitud.recurso_id == recurso.id,
                Solicitud.tipo_solicitud == TipoSolicitud.SIMPLE,
            )
        )
        if solicitud is None:
            solicitud = crear_solicitud(
                db,
                solicitante_id=prestatario.id,
                recurso_id=recurso.id,
                tipo_solicitud=TipoSolicitud.SIMPLE,
            )
        if solicitud.estado != EstadoSolicitud.SOLICITADA:
            continue
        solicitud = aceptar_solicitud(
            db,
            solicitud_id=solicitud.id,
            custodio_id=custodio.id,
            modalidad_uso=modalidad,
            fecha_limite=ahora_demo + timedelta(days=dias),
            condicion_entrega="Buen estado",
            garantia=garantia,
            ahora=ahora_demo,
        )
        if resultado is not None:
            condicion = {
                "OK": "Buen estado, sin daños",
                "OK_TARDE": "Buen estado, devuelto fuera de plazo",
                "DANADO": "Llegó con la tapa rota",
                "PERDIDO": "El prestatario reportó que lo perdió",
            }[resultado]
            registrar_devolucion(
                db,
                prestamo_id=solicitud.prestamo_id,
                condicion_devolucion=condicion,
                danado=resultado == "DANADO",
                perdido=resultado == "PERDIDO",
            )
        nuevos += 1
    return nuevos


def _sembrar_reserva(db: Session) -> int:
    """Crea una reserva futura para un recurso con préstamo activo."""
    usuario = db.scalar(select(Usuario).where(Usuario.email == "diego@unsa.edu.pe"))
    recurso = db.scalar(select(Recurso).where(Recurso.codigo == "LIB-002"))
    if usuario is None or recurso is None:
        return 0
    existe = db.scalar(
        select(Reserva.id)
        .where(Reserva.usuario_id == usuario.id, Reserva.recurso_id == recurso.id)
        .limit(1)
    )
    if existe is not None:
        return 0

    fecha = datetime.now(ZoneInfo("America/Lima")).date() + timedelta(days=3)
    db.add(
        Reserva(
            usuario_id=usuario.id,
            recurso_id=recurso.id,
            fecha=fecha,
            franja="10:00-12:00",
            estado=EstadoReserva.PENDIENTE,
        )
    )
    return 1


def _reset(db: Session) -> None:
    """Borra usuarios y recursos (y lo que dependa de ellos: reservas y préstamos)."""
    db.query(Garantia).delete()
    db.query(Notificacion).delete()
    # Prestamo.solicitud_id referencia a Solicitud: hay que borrar los
    # préstamos antes, si no Postgres rechaza el DELETE de solicitud por la FK.
    db.query(Prestamo).delete()
    db.query(Solicitud).delete()
    db.query(Reserva).delete()
    db.query(UsuarioRol).delete()
    db.query(Usuario).delete()
    db.query(Recurso).delete()
    db.commit()
    print(
        "reset: usuarios, recursos, reservas, préstamos, solicitudes y "
        "notificaciones borrados"
    )


def run(reset: bool = False) -> None:
    init_db()
    db = SessionLocal()
    try:
        if reset:
            _reset(db)

        usuarios = _sembrar_usuarios(db)
        recursos = _sembrar_recursos(db)
        db.commit()
        solicitudes = _sembrar_solicitudes(db)
        db.commit()
        prestamos = _sembrar_prestamos(db)
        # aceptar_solicitud confirma cada préstamo y deja coherentes tanto el
        # estado del recurso como el historial y la notificación.
        reservas = _sembrar_reserva(db)
        db.commit()

        total_u = db.scalar(select(func.count()).select_from(Usuario))
        total_r = db.scalar(select(func.count()).select_from(Recurso))
        total_p = db.scalar(select(func.count()).select_from(Prestamo))
        total_s = db.scalar(select(func.count()).select_from(Solicitud))
        total_res = db.scalar(select(func.count()).select_from(Reserva))

        print(f"seeds: +{usuarios} usuarios, +{recursos} recursos, "
              f"+{solicitudes} solicitudes, +{prestamos} préstamos, "
              f"+{reservas} reservas "
              f"(total: {total_u} usuarios, {total_r} recursos, "
              f"{total_s} solicitudes, {total_p} préstamos, {total_res} reservas)")
        if usuarios == 0 and recursos == 0 and solicitudes == 0 and prestamos == 0 and reservas == 0:
            print("       nada que insertar, los datos ya estaban cargados")
        else:
            print(f"       contraseña de todos los usuarios: {PASSWORD_DEMO}")
    finally:
        db.close()


if __name__ == "__main__":
    run(reset="--reset" in sys.argv)
