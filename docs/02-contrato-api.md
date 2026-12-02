# Contrato de API — login, usuarios y catálogo

> **Para qué sirve:** es el acuerdo entre backend y frontend para estos endpoints.
> Quien hace el frontend puede maquetar y programar el `fetch`
> **sin esperar** a que el backend esté listo: basta con respetar estas formas.
>
> Alcance: autenticación, gestión de usuarios y roles, catálogo, reservas, préstamos,
> solicitudes, notificaciones, historial y reportes. Las respuestas de estos módulos
> son el contrato vigente para el frontend.
>
> Issues relacionados: #7 y #8 (backend), #10 y #11 (catálogo), #13 y #14 (login),
> y #60 (gestión administrativa de usuarios y roles).

---

## 1. Convenciones generales

| Aspecto | Valor |
|---|---|
| Base URL (desarrollo) | `http://localhost:8000/api` |
| Formato | JSON en request y response (`Content-Type: application/json`) |
| Autenticación | `Authorization: Bearer <access_token>` en todo endpoint salvo `POST /auth/login` |
| Codificación | UTF-8 |

### Formato de error

**Todos** los errores usan la misma forma (es la de FastAPI):

```jsonc
{ "detail": "Credenciales inválidas" }
```

La única excepción es el **422** de validación, que FastAPI genera automáticamente
cuando el JSON enviado no cumple el esquema. Ahí `detail` es una lista:

```jsonc
{ "detail": [ { "loc": ["body", "email"], "msg": "field required", "type": "missing" } ] }
```

> **Para el frontend:** mostrá `detail` si es string; si es lista, mostrá un mensaje
> genérico del tipo "Revisá los datos del formulario". No asumas que siempre es string.

### Códigos de estado

| Código | Cuándo |
|---|---|
| `200` | Operación completada con respuesta |
| `201` | Recurso creado |
| `204` | Operación completada sin cuerpo de respuesta |
| `401` | Sin token, token vencido/inválido, o credenciales incorrectas en el login |
| `403` | Autenticado, pero sin permiso para la acción solicitada. |
| `404` | El recurso no existe |
| `409` | Conflicto con una regla de negocio o con el estado actual del registro |
| `422` | El JSON enviado o un parámetro de consulta no cumple el esquema |

---

## 2. `POST /api/auth/login` — RF7

Público (no lleva token). Devuelve el JWT con el que se firman las demás llamadas.

### Request

```jsonc
{
  "email": "yuber.velazco@unsa.edu.pe",
  "password": "secreto123"
}
```

| Campo | Tipo | Obligatorio | Notas |
|---|---|---|---|
| `email` | string | sí | Se usa el email, **no** el código, como identificador de login; se recortan espacios y no se distinguen mayúsculas |
| `password` | string | sí | En texto plano sobre HTTPS; el backend compara contra el hash bcrypt |

### Response `200`

```jsonc
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "bearer",
  "user": {
    "id": 1,
    "codigo": "20200012",
    "nombres": "Yuber Elmer Velazco Paredes",
    "email": "yuber.velazco@unsa.edu.pe",
    "roles": ["DOCENTE", "CUSTODIO_CE"],
    "activo": true
  }
}
```

| Campo | Tipo | Notas |
|---|---|---|
| `access_token` | string | JWT. Vence a las 8 h (`JWT_EXPIRE_MINUTES=480`) |
| `token_type` | string | Siempre `"bearer"` |
| `user.roles` | string[] | **Siempre un array**, aunque tenga un solo rol. Valores del enum `Rol` (§4) |
| `user.activo` | boolean | Siempre `true` en esta respuesta: una cuenta inactiva no llega a loguearse |

> `user` viene incluido en la respuesta del login a propósito: evita que el frontend
> tenga que llamar a `/auth/me` inmediatamente después para saber a qué pantalla redirigir.

### Errores

| Código | Cuerpo | Cuándo |
|---|---|---|
| `401` | `{ "detail": "Credenciales inválidas" }` | Email inexistente **o** contraseña incorrecta |
| `401` | `{ "detail": "Usuario inactivo" }` | Existe y la contraseña es correcta, pero `activo = false` |
| `422` | lista de validación | Falta `email` o `password`, o el email está malformado |

> **Seguridad:** email inexistente y contraseña incorrecta devuelven **el mismo**
> mensaje a propósito, para no revelar qué emails están registrados.

### `GET /api/auth/me`

Sirve para revalidar la sesión al recargar la página. Requiere token y devuelve
exactamente el mismo objeto que `user` del login (sin envolver):

```jsonc
{ "id": 1, "codigo": "20200021", "nombres": "Jesus Alberto Alfaro Buiza",
  "email": "jesus.alfaro@unsa.edu.pe", "roles": ["ESTUDIANTE"], "activo": true }
```

| Código | Cuerpo | Cuándo |
|---|---|---|
| `401` | `{ "detail": "No autenticado" }` | Falta el header `Authorization` |
| `401` | `{ "detail": "Token inválido o expirado" }` | Token malformado, firmado con otra clave, vencido, o el usuario ya no existe |
| `401` | `{ "detail": "Usuario inactivo" }` | La cuenta fue desactivada después de emitirse el token |

> Los roles se leen de la base de datos en cada request, no del token: si un administrador
> le quita un rol a alguien, el cambio aplica en la siguiente llamada sin esperar a que
> venza el JWT. Lo mismo con la desactivación de la cuenta.

### Anexo RF7 — Gestión administrativa de usuarios y roles

Los cuatro endpoints requieren un token válido y el rol `ADMINISTRADOR_SISTEMA`.
No existe registro público de cuentas. Una cuenta creada queda activa y recibe la
contraseña inicial indicada por el administrador; la base de datos almacena su hash
bcrypt. La contraseña original nunca aparece en una respuesta.

#### GET `/api/usuarios` — Listar usuarios

Devuelve un array ordenado por nombres y luego por ID. Cada elemento contiene
`id`, `codigo`, `nombres`, `email`, `roles` y `activo`. No expone `password_hash`.
Si no hay usuarios, responde `[]`.

```json
[
  {
    "id": 1,
    "codigo": "20260001",
    "nombres": "Ana Pérez",
    "email": "ana.perez@unsa.edu.pe",
    "roles": ["ESTUDIANTE"],
    "activo": true
  }
]
```

#### POST `/api/usuarios` — Crear cuenta

Request:

```json
{
  "codigo": "20260001",
  "nombres": "Ana Pérez",
  "email": "ana.perez@unsa.edu.pe",
  "password": "contraseña-inicial",
  "roles": ["ESTUDIANTE"]
}
```

`codigo` admite 1–20 caracteres y `nombres` 1–120; ambos se recortan en los
extremos. `email` debe ser válido, admite hasta 120 caracteres y se guarda en
minúsculas. `password` es obligatorio y no puede superar 72 bytes UTF-8
(límite de bcrypt). `roles` debe contener al menos un valor de `Rol` y no puede
repetir valores.

Responde `201` con el objeto público de usuario. Si el código o el correo ya
existen, responde `409`.

El cuerpo de respuesta es el mismo objeto mostrado por `GET /api/usuarios`.

#### PUT `/api/usuarios/{id}/roles` — Reemplazar roles

Request:

```json
{ "roles": ["DOCENTE", "CUSTODIO_CE"] }
```

La lista sustituye todos los roles actuales; debe incluir al menos un rol válido
y no repetir valores. Responde `200` con el objeto público actualizado. No permite
quitar el rol de administrador del último administrador activo (responde `409`),
para evitar dejar el sistema sin una cuenta que pueda gestionar usuarios.

#### PATCH `/api/usuarios/{id}/estado` — Activar o desactivar cuenta

Request:

```json
{ "activo": false }
```

Responde `200` con el objeto público actualizado. Una cuenta inactiva no puede
completar `POST /api/auth/login` (`401`, `"Usuario inactivo"`) y pierde el acceso
de inmediato aunque tenga un token todavía vigente: `get_current_user` revisa
`activo` en cada request, no solo al emitir el token. Reactivarla (`activo: true`)
le devuelve el acceso sin generar una contraseña nueva.

Mismo criterio que `PUT /roles` para proteger la cuenta que administra el sistema:
no permite desactivar al último administrador activo (responde `409`), ni siquiera
si el propio administrador se apunta a sí mismo. Si la cuenta ya está en el estado
pedido, no hace nada y responde `200` igual (operación idempotente).

#### Errores de usuarios y roles

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | El usuario autenticado no tiene rol `ADMINISTRADOR_SISTEMA` |
| `404` | El ID de usuario que se quiere modificar no existe |
| `409` | Código/correo duplicado, o se intenta quitar/desactivar al último administrador activo |
| `422` | Código, nombre, correo, contraseña, roles o `activo` no cumplen el esquema |

---

## 3. `GET /api/recursos` — RF1

Lista el catálogo. Requiere estar autenticado (cualquier rol).

### Query params — todos opcionales

| Param | Tipo | Ejemplo | Efecto |
|---|---|---|---|
| `tipo` | enum `TipoRecurso` | `?tipo=LIBRO` | Filtra por tipo de recurso |
| `estado` | enum `EstadoRecurso` | `?estado=DISPONIBLE` | Filtra por estado exacto |
| `disponible` | boolean | `?disponible=true` | Atajo de `estado=DISPONIBLE`. Si se manda junto con `estado`, gana `estado` |
| `q` | string | `?q=clean` | Búsqueda parcial, **sin distinguir mayúsculas**, sobre `nombre` y `codigo` |

Se combinan con AND: `?tipo=LIBRO&disponible=true&q=clean`.

Un valor inválido en `tipo` o `estado` devuelve `422` (lo valida FastAPI con el enum).

### Response `200`

Un **array** (vacío `[]` si no hay coincidencias, nunca `null` ni un 404).

```jsonc
[
  {
    "id": 10,
    "codigo": "LIB-001",
    "nombre": "Clean Code",
    "descripcion": "Manual de estilo y buenas prácticas",
    "ubicacion": "Estante B-2",
    "estado": "DISPONIBLE",
    "gestor": "CENTRO_ESTUDIANTES",
    "tipo_recurso": "LIBRO",
    "disponible": true,
    "isbn": "9780132350884",
    "autor": "Robert C. Martin",
    "categoria": "Software"
  },
  {
    "id": 11,
    "codigo": "DEP-004",
    "nombre": "Balón de fútbol",
    "descripcion": null,
    "ubicacion": "Depósito CE",
    "estado": "PRESTADO",
    "gestor": "CENTRO_ESTUDIANTES",
    "tipo_recurso": "DEPORTIVO",
    "disponible": false,
    "tipo_deportivo": "Fútbol"
  },
  {
    "id": 12,
    "codigo": "ACA-002",
    "nombre": "Proyector Epson X05",
    "descripcion": null,
    "ubicacion": "Oficina de Infraestructura",
    "estado": "DISPONIBLE",
    "gestor": "INFRAESTRUCTURA",
    "tipo_recurso": "ACADEMICO",
    "disponible": true,
    "codigo_patrimonial": "PAT-9981",
    "requiere_aval": true
  }
]
```

### Campos

**Comunes a todo recurso** — siempre presentes:

| Campo | Tipo | Notas |
|---|---|---|
| `id` | int | |
| `codigo` | string | Único en todo el catálogo |
| `nombre` | string | |
| `descripcion` | string \| **null** | |
| `ubicacion` | string \| **null** | |
| `estado` | enum `EstadoRecurso` | |
| `gestor` | enum `Gestor` | |
| `tipo_recurso` | enum `TipoRecurso` | Discrimina qué campos extra trae el objeto |
| `disponible` | boolean | Derivado: `estado == "DISPONIBLE"`. Viene calculado para que el frontend no repita la regla |

**Según `tipo_recurso`** — presentes **solo** en su tipo:

| `tipo_recurso` | Campos extra |
|---|---|
| `LIBRO` | `isbn`, `autor`, `categoria` (string \| null) |
| `DEPORTIVO` | `tipo_deportivo` (string \| null) |
| `ACADEMICO` | `codigo_patrimonial` (string \| null), `requiere_aval` (boolean \| null) |

> ⚠️ **Lo más importante para el frontend:** las claves de un tipo **no aparecen** en los
> objetos de otro tipo — un `DEPORTIVO` no trae la clave `autor` ni siquiera en `null`.
> Accedé siempre con guarda (`recurso.autor ?? "—"`) o ramificá por `tipo_recurso`.
>
> Y ojo con la diferencia: `tipo_recurso` es el enum del sistema; `tipo_deportivo` es
> texto libre que describe el deporte. No son lo mismo.

### Errores

| Código | Cuerpo | Cuándo |
|---|---|---|
| `401` | `{ "detail": "No autenticado" }` | Falta el header `Authorization` o el token venció |
| `422` | lista de validación | `tipo` o `estado` con un valor fuera del enum |

---

### POST `/api/recursos` — Alta

Requiere rol `CUSTODIO_CE`, `CUSTODIO_INFRA` o `ADMINISTRADOR_SISTEMA`. El custodio del CE
solo puede dar de alta `LIBRO`/`DEPORTIVO`; el de Infraestructura, solo `ACADEMICO` (misma
regla que la constraint `chk_gestor_tipo` de la base). El `ADMINISTRADOR_SISTEMA` no tiene
esa restricción: puede dar de alta cualquier tipo.

```jsonc
// Request — un LIBRO. isbn/autor/categoria son del tipo LIBRO; cada tipo tiene los
// suyos (ver la tabla de "Según tipo_recurso" más arriba).
{
  "codigo": "LIB-011",
  "nombre": "Refactoring",
  "descripcion": "Segunda edición",
  "ubicacion": "Estante B-2",
  "tipo_recurso": "LIBRO",
  "isbn": "9780134757599",
  "autor": "Martin Fowler",
  "categoria": "Software"
}
```

`gestor` **no** se manda: el backend lo deriva de `tipo_recurso` para que sea imposible
violar `chk_gestor_tipo`. `estado` es opcional y por defecto `DISPONIBLE`.

**Response `201`** — el recurso creado, misma forma que un item de `GET /api/recursos`.

| Código | Cuándo |
|---|---|
| `401` | No autenticado |
| `403` | El rol del custodio no corresponde al `tipo_recurso` pedido |
| `409` | Ya existe un recurso con ese `codigo` |
| `422` | Falta un campo requerido o un valor no cumple el esquema |

---

### PUT `/api/recursos/{id}` — Editar, cambiar estado o dar de baja

Mismo control de permisos que el alta, pero evaluado contra el `gestor` del recurso que
ya existe (no contra un `tipo_recurso` del body, que esta vez no se manda). Requiere rol
`CUSTODIO_CE`, `CUSTODIO_INFRA` o `ADMINISTRADOR_SISTEMA`; este último puede editar
recursos de cualquier gestor.

Todos los campos del body son **opcionales**: solo se cambia lo que se manda. No existe
`tipo_recurso` en este endpoint — cambiar el tipo no es una edición, es dar de baja y
crear un recurso nuevo.

```jsonc
// Request — cambia solo la ubicación y pone el recurso en mantenimiento.
{
  "ubicacion": "Estante C-1",
  "estado": "MANTENIMIENTO"
}
```

`estado` solo acepta `DISPONIBLE`, `MANTENIMIENTO` o `BAJA` — las transiciones que tiene
sentido hacer a mano. `PRESTADO` y `RESERVADO` los asigna el sistema (al prestar/devolver
o confirmar una reserva); mandarlos aquí es `422`. Dar de baja un recurso es este mismo
endpoint con `{ "estado": "BAJA" }` — no hay un endpoint de baja aparte ni `DELETE`: es
baja lógica, el recurso sigue existiendo pero sale del catálogo (ver `EstadoRecurso` más
abajo).

**Response `200`** — el recurso actualizado, misma forma que un item de
`GET /api/recursos`.

| Código | Cuándo |
|---|---|
| `401` | No autenticado |
| `403` | El rol del custodio no administra el `gestor` de este recurso |
| `404` | No existe un recurso con ese `id` |
| `409` | Ya existe otro recurso con el `codigo` nuevo, o se manda `estado` y el recurso está actualmente `PRESTADO` |
| `422` | `estado` es `PRESTADO`/`RESERVADO`, o algún campo no cumple el esquema |

---

## 4. Valores de los enums

El frontend debe tratarlos como **strings exactos, en mayúsculas**. Son los que viajan
por la API; el texto bonito para el usuario se arma en el frontend.

| Enum | Valores |
|---|---|
| `Rol` | `ESTUDIANTE` · `DOCENTE` · `CUSTODIO_CE` · `CUSTODIO_INFRA` · `ADMINISTRADOR_SISTEMA` |
| `TipoRecurso` | `LIBRO` · `DEPORTIVO` · `ACADEMICO` |
| `EstadoRecurso` | `DISPONIBLE` · `RESERVADO` · `PRESTADO` · `MANTENIMIENTO` · `BAJA` |
| `Gestor` | `CENTRO_ESTUDIANTES` · `INFRAESTRUCTURA` |

Regla de coherencia que garantiza el backend: los `ACADEMICO` siempre tienen
`gestor = INFRAESTRUCTURA`, y los `LIBRO` / `DEPORTIVO` siempre `CENTRO_ESTUDIANTES`.

`BAJA` retira el recurso del catálogo para siempre (a mano vía `PUT`, o automático
cuando una devolución reporta el recurso como perdido — Anexo RF3). A diferencia de
`MANTENIMIENTO`, no es una transición pensada para revertirse sola, aunque nada lo
impide (un `PUT` con `estado: "DISPONIBLE"` lo reactiva).

---

## 5. Cómo lo consume el frontend

Guardá el token al hacer login y mandalo en cada llamada posterior:

```js
// 1. Login
const res = await fetch("http://localhost:8000/api/auth/login", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ email, password }),
});
if (!res.ok) {
  const err = await res.json();
  throw new Error(typeof err.detail === "string" ? err.detail : "Datos inválidos");
}
const { access_token, user } = await res.json();
localStorage.setItem("token", access_token);

// 2. Catálogo, ya con el token
const recursos = await fetch("http://localhost:8000/api/recursos?disponible=true", {
  headers: { Authorization: `Bearer ${localStorage.getItem("token")}` },
}).then((r) => r.json());
```

Si una llamada devuelve `401`, borrá el token y mandá al usuario al login: significa
que la sesión venció.

> El helper reutilizable que envuelve esto vive en `frontend/js/api.js` (issue #5).

### CORS

El backend solo acepta los orígenes listados en `CORS_ORIGINS`. Ya vienen habilitados:

- `http://localhost:5500` y `http://127.0.0.1:5500` — Live Server de VS Code
- `http://localhost:8080` — solo si levantás con Docker (está en `docker-compose.yml`)

Si servís el frontend en otro puerto, agregalo a `CORS_ORIGINS` (en `docker-compose.yml`
si usás Docker, o en `backend/.env` si corrés con venv) o la petición falla en el
navegador aunque el endpoint funcione bien desde Swagger.

---

## 6. Pendiente de definir

- Paginación de `GET /api/recursos`. Para el 30% el catálogo es chico y se devuelve
  completo. La convención ya quedó fijada en `GET /api/historial` (Anexo RF6):
  `?limite/?offset` en español, igual que el resto de los query params de la API
  (`mias`, `pendientes`, `estado`). Falta aplicarla a `/recursos` cuando el catálogo
  crezca lo suficiente para justificarlo.
- Orden por defecto de `GET /api/recursos` (hoy: sin orden garantizado; conviene fijar `codigo ASC`).
- `RESERVADO` está en el enum pero ningún código lo asigna: una reserva (Anexo RF2)
  aparta una franja horaria futura, no bloquea el recurso completo, así que un recurso
  con una reserva pendiente sigue `DISPONIBLE` para usarse hoy. Si se decide que una
  reserva confirmada sí deba bloquear el recurso, falta esa regla y qué pasa si se
  confirma sobre un recurso ya `PRESTADO`.

---

## Anexo RF2 — Reservas

### POST `/api/reservas` — Crear reserva

Requiere autenticación mediante `Authorization: Bearer <access_token>`.

### Request

```json
{
  "recurso_id": 10,
  "fecha": "2099-09-25",
  "franja": "10:00-12:00",
  "tipo": "SIMPLE"
}
```

La reserva debe corresponder a un recurso no disponible. El puente hacia el préstamo
es: un custodio confirma la reserva (`POST /api/reservas/{id}/confirmar`, más abajo),
y luego la recoge dentro del plazo registrando el préstamo (`POST /api/prestamos` o
`POST /api/solicitudes/{id}/aceptar`, Anexo RF3/RF4, con `reserva_id`). Sigue sin
enlazar una solicitud rechazada por indisponibilidad con una reserva automáticamente.

| Campo | Tipo | Obligatorio | Notas |
|---|---|---|---|
| `recurso_id` | int | Sí | ID del recurso que se quiere reservar |
| `fecha` | string (`YYYY-MM-DD`) | Sí | Debe ser hoy o una fecha futura, y **no puede ser sábado ni domingo** (ver abajo). Si es hoy, la hora inicial debe ser posterior a la hora local actual (America/Lima). |
| `franja` | string | Sí | Intervalo de 24 horas con formato exacto `HH:MM-HH:MM`; la hora final debe ser posterior a la inicial, y **ambos extremos deben caer entre 8:00 y 19:00** (ver abajo). |

**Horario de atención:** Centro de Estudiantes e Infraestructura no atienden sábados ni domingos, ni fuera de 8:00-19:00. Esto aplica tanto a `fecha`/`franja` acá como al momento real de entrega de un préstamo (Anexo RF3, `POST /api/prestamos` y `POST /api/solicitudes/{id}/aceptar`): si nadie está trabajando en ese instante, no se puede registrar la entrega. Por la misma razón, cuando el backend calcula `fecha_limite` automáticamente (sin que el custodio la envíe explícita), y el plazo por defecto cae sábado o domingo, se corre al lunes siguiente — un vencimiento no puede caer un día que nadie puede recibir la devolución.
| `tipo` | enum `TipoPrestamo` | No (default `SIMPLE`) | `SIMPLE`, `POR_CURSO` o `EXCEPCIONAL`. Se valida contra el mismo invariante tipo↔recurso de `POST /api/prestamos` (Anexo RF3): `SIMPLE` solo en `LIBRO`/`DEPORTIVO`; `POR_CURSO`/`EXCEPCIONAL` solo en `ACADEMICO`. |

El backend asigna `usuario_id`, `estado`, `prioridad` y `created_at`; no se envían en el request. La cola se atiende por FIFO (`created_at` ascendente; el ID desempata registros con la misma marca de tiempo). `prioridad` se conserva por compatibilidad con el esquema previo y vale `0`; no cambia el orden. `tipo` no se persiste en la fila de la reserva (la tabla `reserva` no tiene esa columna, ver `01-sdd.md` §3.3).

### Response `201`

Devuelve un objeto `ReservaPublica`:

```json
{
  "id": 1,
  "usuario_id": 1,
  "recurso_id": 10,
  "recurso": { "id": 10, "codigo": "LIB-001", "nombre": "Clean Code", "...": "resto de RecursoPublico" },
  "fecha": "2099-09-25",
  "franja": "10:00-12:00",
  "estado": "PENDIENTE",
  "prioridad": 0,
  "fecha_limite_recogida": null,
  "created_at": "2099-09-24T15:30:00-05:00"
}
```

`recurso` es el mismo objeto `RecursoPublico` que devuelve `GET /api/recursos` (docs/02-contrato-api.md Sección 3); se incluye anidado para que el frontend no tenga que pedir el catálogo completo solo para mostrar el nombre. `fecha_limite_recogida` es `null` hasta que se confirma (ver `POST /api/reservas/{id}/confirmar`).

`EstadoReserva`: `PENDIENTE`, `CONFIRMADA`, `CANCELADA`, `VENCIDA` o `ATENDIDA`.

| Estado | Significado |
|---|---|
| `PENDIENTE` | Creada, en cola FIFO del recurso |
| `CONFIRMADA` | Un custodio la confirmó; el usuario tiene 72 horas para recogerla antes de que venza sola |
| `ATENDIDA` | Se recogió a tiempo: ya existe un `Prestamo` con esta reserva como origen |
| `VENCIDA` | Pasó su franja sin confirmarse, o pasó el plazo de recogida tras confirmarse, sin atenderse |
| `CANCELADA` | El propio dueño la canceló (solo posible en `PENDIENTE`) |

El vencimiento (`VENCIDA`) se evalúa de forma perezosa, igual que la expiración de
sanciones: no hay ningún proceso en segundo plano, se recalcula en cada `POST`/`GET`
de este anexo.

### Errores de `POST /api/reservas`

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `404` | El recurso indicado no existe |
| `409` | El recurso está disponible y no requiere reserva |
| `409` | La fecha o la hora de inicio ya pasó, la hora final no supera la inicial o `tipo` no corresponde al recurso |
| `409` | El recurso está en mantenimiento |
| `409` | El mismo usuario ya tiene una reserva pendiente/confirmada para el mismo recurso, fecha y franja |
| `409` | `fecha` cae en sábado/domingo, o `franja` queda fuera de 8:00-19:00 |
| `409` | El usuario tiene una sanción vigente |
| `422` | `fecha`, `franja` o `tipo` no cumplen el formato esperado |

Las sanciones por retraso vencen 72 horas después de registrarse la devolución. Las de daño o pérdida permanecen vigentes hasta que el custodio registre la reparación o reposición.

La expiración se evalúa en las operaciones protegidas y al consultar el historial: al cumplirse
las 72 horas, la sanción deja de bloquear; el siguiente acceso registra además el evento
`VENCIDA` y cambia `activa` a `false`. No se ejecuta un proceso en segundo plano.

### GET `/api/reservas` — Listar reservas

Requiere autenticación. El comportamiento depende de los query params:

| Query | Quién puede | Qué devuelve |
|---|---|---|
| `mias=true` | Cualquier usuario autenticado | Las reservas propias, cualquier estado. Tiene prioridad: si se envía junto a `recurso_id`, se ignora `recurso_id`. |
| `recurso_id=<id>` (sin `mias=true`) | `CUSTODIO_CE`, `CUSTODIO_INFRA` o `ADMINISTRADOR_SISTEMA` | La cola de ese recurso puntual: reservas `PENDIENTE` y `CONFIRMADA`, orden FIFO (`created_at` ascendente, `id` desempata). |
| Ninguno de los dos | `CUSTODIO_CE`, `CUSTODIO_INFRA` o `ADMINISTRADOR_SISTEMA` | La cola de todos los recursos que administra según su(s) rol(es) (`CUSTODIO_CE` → recursos de Centro de Estudiantes, `CUSTODIO_INFRA` → de Infraestructura). Un `ADMINISTRADOR_SISTEMA` sin ninguno de esos dos roles recibe `[]`: la supervisión no sustituye a ser el custodio real de algún gestor. |
| Ninguno de los dos | Cualquier otro usuario | `403` |

Cada modo vence perezosamente (igual que `POST /api/reservas`) las reservas que correspondan antes de listar. Devuelve un array de objetos `ReservaPublica` (misma estructura que el `POST`); `[]` si no hay resultados.

| Código | Cuándo |
|---|---|
| `200` | Devuelve el listado según el modo aplicado |
| `401` | Falta el token o es inválido/expiró |
| `403` | No se envía `mias=true` y el usuario no tiene rol de custodio ni de administrador |
| `422` | `mias` o `recurso_id` no cumplen su tipo (`bool`/`int`) |

### POST `/api/reservas/{id}/confirmar` — Confirmar una reserva

Requiere rol `CUSTODIO_CE` o `CUSTODIO_INFRA` — el que administra el recurso de la
reserva, según `Recurso.gestor` (mismo criterio que el resto del contrato). A
diferencia de `GET /api/reservas`, `ADMINISTRADOR_SISTEMA` no puede confirmar por sí
mismo: tiene visibilidad de la cola, pero no la capacidad de operarla si no es también
`CUSTODIO_CE`/`CUSTODIO_INFRA`.

No recibe body. Solo se puede confirmar una reserva en estado `PENDIENTE`. Al
confirmarla: `estado` pasa a `CONFIRMADA` y se fija
`fecha_limite_recogida = ahora + 72 horas` — el plazo que tiene el usuario para
recogerla (registrando el préstamo con este `reserva_id`, ver Anexo RF3/RF4,
`POST /api/prestamos` o `POST /api/solicitudes/{id}/aceptar`) antes de que venza sola.

### Response `200`

Devuelve el objeto `ReservaPublica` actualizado (mismo formato que el `POST` de
creación), con `estado: "CONFIRMADA"` y `fecha_limite_recogida` ya con valor.

| Código | Cuándo |
|---|---|
| `200` | La reserva estaba `PENDIENTE` y queda `CONFIRMADA` |
| `401` | Falta el token o es inválido/expiró |
| `403` | El usuario no tiene `CUSTODIO_CE`/`CUSTODIO_INFRA`, o tiene el rol pero no administra el recurso de esta reserva (p. ej. `CUSTODIO_CE` sobre un recurso de Infraestructura) |
| `404` | La reserva no existe |
| `409` | La reserva no está en estado `PENDIENTE` (ya está `CONFIRMADA`, `VENCIDA`, `ATENDIDA` o `CANCELADA`) |

### DELETE `/api/reservas/{id}` — Cancelar una reserva

Requiere autenticación. Solo el dueño puede cancelar su reserva. La reserva no se elimina de la base de datos: su estado cambia a `CANCELADA`. Solo se pueden cancelar reservas en estado `PENDIENTE`.

Devuelve `204` sin cuerpo cuando la cancelación se completa.

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | La reserva pertenece a otro usuario |
| `404` | La reserva no existe |
| `409` | La reserva no está en estado `PENDIENTE` |

---

## Anexo RF3/RF4 — Solicitudes

> **Decisión (ver `00-contexto-alcance-propuesta.md` §8, hallazgo #13):** ya no hay registro
> directo de un préstamo sin solicitud previa. Todo préstamo —incluido SIMPLE— nace de una
> `Solicitud`. El flujo normal del custodio deja de ser llamar a `POST /api/prestamos`
> directamente: llama a `POST /api/solicitudes/{id}/aceptar`, que crea el préstamo
> internamente (mismas reglas y errores que el Anexo RF3 de abajo) y lo devuelve. El endpoint
> `POST /api/prestamos` se documenta igual por si el backend lo necesita como función interna,
> pero el frontend no debe llamarlo directo para un préstamo que empezó como solicitud.

### POST `/api/solicitudes` — Crear solicitud

Requiere autenticación. Cualquier cuenta activa puede crear la solicitud. Si el usuario tiene
una sanción vigente, responde `409` con el motivo y, para retraso, la fecha de fin del bloqueo.

#### Request

```json
{
  "recurso_id": 10,
  "tipo_solicitud": "SIMPLE",
  "motivo": null
}
```

| Campo | Tipo | Obligatorio | Notas |
|---|---|---|---|
| `recurso_id` | int | Sí | Recurso que se quiere pedir |
| `tipo_solicitud` | enum `TipoSolicitud` | Sí | `SIMPLE`, `POR_CURSO` o `EXCEPCIONAL` |
| `motivo` | string o `null` | Solo si `tipo_solicitud != SIMPLE` | Curso/tesis/proyecto que justifica el uso académico |

El backend asigna `solicitante_id`, `estado` (inicia en `SOLICITADA`) y `created_at`.

#### Response `201`

Devuelve un objeto `SolicitudPublica`:

```json
{
  "id": 1,
  "solicitante_id": 1,
  "solicitante": { "id": 1, "codigo": "20200021", "nombres": "Jesus Alberto Alfaro Buiza" },
  "recurso_id": 10,
  "recurso": { "id": 10, "codigo": "LIB-001", "nombre": "Clean Code", "...": "resto de RecursoPublico" },
  "tipo_solicitud": "SIMPLE",
  "motivo": null,
  "estado": "SOLICITADA",
  "avalado_por_id": null,
  "autorizado_por_id": null,
  "aceptado_por_id": null,
  "prestamo_id": null,
  "created_at": "2026-10-22T09:00:00-05:00"
}
```

`EstadoSolicitud`: `SOLICITADA` · `AVALADA` · `AUTORIZADA` · `ACEPTADA` · `RECHAZADA`. El
camino depende de `tipo_solicitud` (ver `00-contexto-alcance-propuesta.md` §4):
`SIMPLE` va `SOLICITADA → ACEPTADA`; `POR_CURSO` va `SOLICITADA → AVALADA → ACEPTADA`;
`EXCEPCIONAL` va `SOLICITADA → AVALADA → AUTORIZADA → ACEPTADA`. `RECHAZADA` es posible
desde cualquier paso previo a `ACEPTADA`.

#### Errores

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `404` | `recurso_id` no existe |
| `409` | El recurso no está disponible; para una fecha futura se debe crear una reserva |
| `409` | `tipo_solicitud=SIMPLE` sobre un recurso `ACADEMICO`, o `POR_CURSO`/`EXCEPCIONAL` sobre uno que no lo es (mismo invariante tipo↔recurso del Anexo RF3) |
| `409` | El solicitante ya tiene una solicitud del mismo recurso en estado `SOLICITADA`, `AVALADA` o `AUTORIZADA` ("Ya tienes una solicitud pendiente para este recurso"). Una `RECHAZADA` o `ACEPTADA` no bloquea una nueva |
| `422` | Falta `motivo` con `tipo_solicitud` distinto de `SIMPLE` |

---

### GET `/api/solicitudes` — Listar solicitudes

Requiere autenticación. Dos modos, combinables con `estado`:

| Param | Tipo | Efecto |
|---|---|---|
| `mias` | boolean | `true`: solo las solicitudes del usuario autenticado (como solicitante) |
| `pendientes` | boolean | `true`: la bandeja de lo que el usuario autenticado puede resolver ahora — `DOCENTE` ve `SOLICITADA` de `POR_CURSO`/`EXCEPCIONAL`; `ADMINISTRADOR_SISTEMA` ve `AVALADA` de `EXCEPCIONAL`; `CUSTODIO_CE`/`CUSTODIO_INFRA` ven lo que ya pueden aceptar, filtrado por el `gestor` de su recurso |
| `estado` | enum `EstadoSolicitud` | Filtra por estado exacto |

Sin `mias=true` ni `pendientes=true`, un usuario sin rol de aprobación recibe `403`.

#### Response `200`

Un array de `SolicitudPublica` (`[]` si no hay coincidencias).

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | Pide la bandeja de pendientes sin tener ningún rol de aprobación |
| `422` | `estado` no es un valor válido del enum |

---

### POST `/api/solicitudes/{id}/avalar` — Aval del docente

Requiere rol `DOCENTE`. Solo aplica a `tipo_solicitud` `POR_CURSO` o `EXCEPCIONAL` en estado `SOLICITADA`. Pasa a `AVALADA` y guarda `avalado_por_id`.

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | El usuario no es `DOCENTE` |
| `404` | La solicitud no existe |
| `409` | La solicitud no está en `SOLICITADA`, o `tipo_solicitud=SIMPLE` (no requiere aval) |

### POST `/api/solicitudes/{id}/autorizar` — Autorización de Dirección

Requiere rol `ADMINISTRADOR_SISTEMA`. Solo aplica a `tipo_solicitud=EXCEPCIONAL` en estado `AVALADA`. Pasa a `AUTORIZADA` y guarda `autorizado_por_id`.

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | El usuario no es `ADMINISTRADOR_SISTEMA` |
| `404` | La solicitud no existe |
| `409` | La solicitud no está en `AVALADA`, o `tipo_solicitud != EXCEPCIONAL` |

### POST `/api/solicitudes/{id}/aceptar` — Aceptación del custodio

Requiere rol `CUSTODIO_CE` (si el recurso es `LIBRO`/`DEPORTIVO`) o `CUSTODIO_INFRA` (si es `ACADEMICO`). La solicitud debe estar en el último estado antes de `ACEPTADA` según su tipo (`SOLICITADA` para SIMPLE, `AVALADA` para POR_CURSO, `AUTORIZADA` para EXCEPCIONAL).

#### Request

```json
{
  "modalidad_uso": "RETIRO_TEMPORAL",
  "condicion_entrega": "Buen estado",
  "garantia": { "tipo": "CARNET", "valor": 0 }
}
```

Mismos campos que el `POST /api/prestamos` del Anexo RF3 (sin `recurso_id`, `prestatario_id` ni `tipo_prestamo`: se toman de la solicitud). Al aceptar: pasa a `ACEPTADA`, guarda `aceptado_por_id`, **crea el `Prestamo`** (con las mismas reglas/errores del Anexo RF3) y **genera una `Notificacion`** de tipo `SOLICITUD_ACEPTADA` para el solicitante (ver Anexo de Notificaciones).

#### Response `201`

El objeto `SolicitudPublica` con `estado: "ACEPTADA"` y `prestamo_id` apuntando al `PrestamoPublico` recién creado.

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | El usuario no tiene el rol de custodio que corresponde al `gestor` del recurso |
| `404` | La solicitud no existe |
| `409` | La solicitud no está en el estado previo esperado para su tipo |
| `409` | El recurso ya no está `DISPONIBLE` |
| `409` | (los mismos 409 de validación de `POST /api/prestamos`, Anexo RF3) |

### POST `/api/solicitudes/{id}/rechazar` — Rechazo

Requiere el rol que corresponde al paso **pendiente** de la solicitud (docente si está en `SOLICITADA` de un académico, administrador del sistema si está en `AVALADA` de un `EXCEPCIONAL`, o el custodio correspondiente en cualquier paso). Pasa a `RECHAZADA` y genera una `Notificacion` de tipo `SOLICITUD_RECHAZADA` para el solicitante.

#### Request

```json
{ "motivo_rechazo": "El equipo ya está comprometido para otro curso" }
```

| Campo | Tipo | Obligatorio |
|---|---|---|
| `motivo_rechazo` | string o `null` | No |

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | El usuario no tiene el rol que corresponde al paso pendiente |
| `404` | La solicitud no existe |
| `409` | La solicitud ya está en `ACEPTADA` o `RECHAZADA` |

---

## Anexo — Notificaciones

Avisos **dentro de la plataforma** (no hay email ni push) generados automáticamente al
aceptar o rechazar una `Solicitud`.

### GET `/api/notificaciones` — Listar mis notificaciones

Requiere autenticación. Devuelve solo las notificaciones del usuario autenticado (no existe
un modo "de todos").

| Param | Tipo | Efecto |
|---|---|---|
| `leidas` | boolean | `?leidas=false` muestra solo las no leídas. Sin el parámetro, muestra todas |

#### Response `200`

```json
[
  {
    "id": 1,
    "usuario_id": 1,
    "solicitud_id": 7,
    "tipo": "SOLICITUD_ACEPTADA",
    "mensaje": "Tu solicitud de \"Clean Code\" fue aceptada. Preséntate en el Centro de Estudiantes antes de las 18:00 de hoy para recogerlo.",
    "leida": false,
    "created_at": "2026-10-22T09:15:00-05:00"
  }
]
```

`TipoNotificacion`: `SOLICITUD_ACEPTADA` · `SOLICITUD_RECHAZADA`. El `mensaje` lo compone el
backend; si la solicitud generó una `Reserva` en vez de un préstamo inmediato, incluye la
`fecha`/`franja` reservada en vez de "antes de las 18:00 de hoy".

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `422` | `leidas` no es un booleano válido |

### PATCH `/api/notificaciones/{id}` — Marcar como leída

Requiere autenticación. Solo el dueño de la notificación puede marcarla.

#### Request

```json
{ "leida": true }
```

#### Response `200`

Devuelve `{ "leida": true }` (o el valor enviado en la actualización).

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | La notificación pertenece a otro usuario |
| `404` | La notificación no existe |

---

## Anexo RF3 — `POST /api/prestamos`

Requiere autenticación con `Authorization: Bearer <access_token>` y rol `CUSTODIO_CE` o `CUSTODIO_INFRA`.

### Request

~~~json
{
  "recurso_id": 10,
  "prestatario_id": 1,
  "reserva_id": null,
  "tipo_prestamo": "SIMPLE",
  "modalidad_uso": "RETIRO_TEMPORAL",
  "condicion_entrega": "Buen estado",
  "garantia": {
    "tipo": "CARNET",
    "valor": 0
  }
}
~~~

| Campo | Tipo | Obligatorio | Notas |
|---|---|---|---|
| `recurso_id` | int | Sí | ID del recurso |
| `prestatario_id` | int | Sí | ID del usuario que recibe el préstamo |
| `reserva_id` | int o `null` | No | Reserva asociada, si corresponde |
| `fecha_limite` | string (ISO 8601) o `null` | No | Si no se manda, `prestamo_service` la calcula: DEPORTIVO vence al final del día de la entrega (préstamo del mismo día, §5 del alcance); LIBRO suma 7 días; ACADEMICO POR_CURSO suma 1 día y EXCEPCIONAL suma 3 días. Son plazos provisionales hasta que el equipo defina duraciones oficiales |
| `tipo_prestamo` | enum `TipoPrestamo` | Sí | `SIMPLE`, `POR_CURSO` o `EXCEPCIONAL` |
| `modalidad_uso` | enum `ModalidadUso` | Sí | `EN_SITIO` o `RETIRO_TEMPORAL` |
| `condicion_entrega` | string o `null` | No | Condición del recurso al entregarlo |
| `garantia` | objeto o `null` | No | Garantía asociada al préstamo |

En `garantia`, `tipo` es obligatorio y admite hasta 60 caracteres. `valor` es decimal con hasta 10 dígitos y 2 decimales; si se omite, vale `0`.

El backend asigna `registrado_por_id`, `fecha_entrega` y `estado`; y `fecha_limite` si no vino en el request. Al crear el préstamo, `estado` inicia en `ACTIVO`; `fecha_devolucion` y `condicion_devolucion` empiezan en `null`.

### Response `201`

~~~json
{
  "id": 1,
  "recurso_id": 10,
  "recurso": { "id": 10, "codigo": "LIB-001", "nombre": "Clean Code", "...": "resto de RecursoPublico" },
  "prestatario_id": 1,
  "registrado_por_id": 3,
  "reserva_id": null,
  "fecha_entrega": "2026-10-07T05:00:00Z",
  "fecha_limite": "2026-10-10T12:00:00Z",
  "fecha_devolucion": null,
  "estado": "ACTIVO",
  "tipo_prestamo": "SIMPLE",
  "modalidad_uso": "RETIRO_TEMPORAL",
  "condicion_entrega": "Buen estado",
  "condicion_devolucion": null,
  "garantia": {
    "id": 1,
    "prestamo_id": 1,
    "tipo": "CARNET",
    "valor": "0.00",
    "devuelta": false
  }
}
~~~

`recurso` es el mismo objeto `RecursoPublico` de la Sección 3, anidado. `garantia` será `null` si el préstamo no tiene una asociada. `valor` se devuelve como cadena decimal para conservar su precisión.

### Errores de `POST /api/prestamos`

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | El usuario no es `CUSTODIO_CE` ni `CUSTODIO_INFRA` |
| `404` | `recurso_id`, `prestatario_id` o el registrador no existen |
| `409` | `registrado_por_id == prestatario_id` ("El registrador no puede ser el prestatario") |
| `409` | El recurso no está `DISPONIBLE` |
| `409` | El prestatario tiene una sanción vigente |
| `409` | `tipo_prestamo=SIMPLE` sobre un recurso `ACADEMICO`, o `POR_CURSO`/`EXCEPCIONAL` sobre uno que no lo es |
| `409` | `tipo_prestamo=EXCEPCIONAL` con `modalidad_uso` distinta de `RETIRO_TEMPORAL` |
| `409` | Se registra fuera del horario de atención: sábado/domingo, o fuera de 8:00-19:00 (hora de Lima) — ver Anexo de Reservas |

---

### POST `/api/prestamos/{id}/devolucion` — Registrar devolución

Requiere autenticación con rol `CUSTODIO_CE` o `CUSTODIO_INFRA`.

#### Request

~~~json
{ "condicion_devolucion": "Buen estado, sin daños", "danado": false, "perdido": false }
~~~

| Campo | Tipo | Obligatorio | Notas |
|---|---|---|---|
| `condicion_devolucion` | string o `null` | No | |
| `danado` | boolean | No (default `false`) | Si es `true`, el recurso pasa a `MANTENIMIENTO` en vez de `DISPONIBLE` |
| `perdido` | boolean | No (default `false`) | Si es `true`, el recurso pasa a `BAJA` y se retira del catálogo |

Solo se pueden devolver préstamos en estado `ACTIVO` o `ATRASADO`. Al devolver, `estado` pasa a `DEVUELTO`, se completa `fecha_devolucion` y se guardan los indicadores `danado` y `perdido`. Si `perdido` es `true`, el recurso pasa a `BAJA`; si solo `danado` es `true`, pasa a `MANTENIMIENTO`; si ninguno, queda `DISPONIBLE`. Cuando hay daño o pérdida se cancelan las reservas pendientes del recurso. Se crea una sanción `DANIO` o `PERDIDA`; si además la devolución fue tardía, se crea otra sanción `RETRASO`. Si ambos indicadores de condición son `true`, `PERDIDA` prevalece sobre `DANIO`, porque el recurso perdido no puede repararse. La devolución, las sanciones y sus eventos se guardan en una misma transacción.

#### Response `200`

Mismo objeto `PrestamoPublico` de arriba, ya con `estado: "DEVUELTO"`.

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | El usuario no es `CUSTODIO_CE` ni `CUSTODIO_INFRA` |
| `404` | El préstamo no existe |
| `409` | El préstamo no está `ACTIVO` ni `ATRASADO` |

---

## Anexo RF5 — Sanciones

Todas las rutas requieren autenticación. `Sancion` se vincula al prestatario y al préstamo;
el custodio solo puede gestionar sanciones de recursos que administra. Un usuario normal solo
consulta sus propios registros; el administrador puede consultar todas las sanciones.

### GET `/api/sanciones?mias=true` — Mis sanciones

Devuelve las sanciones propias con el préstamo, recurso y lista cronológica de eventos.
`activas=true` limita el resultado a sanciones vigentes; `activas=false` devuelve las cerradas.

### GET `/api/sanciones/bloqueo` — Mi estado de bloqueo

Indica si el usuario autenticado está bloqueado ahora mismo (mismo chequeo que usan
internamente `POST /solicitudes`, `POST /reservas` y `POST /prestamos`), sin necesidad de
intentar una de esas operaciones para enterarse.

```jsonc
{ "bloqueado": true, "mensaje": "Tienes una sanción activa por daño. El bloqueo termina cuando el custodio registre la reparación del recurso.", "motivo": "DANIO", "fin": null }
```

Si `bloqueado` es `false`, los demás campos vienen en `null`. `fin` es `null` tanto si no hay
bloqueo como si la sanción bloqueante es `DANIO`/`PERDIDA` sin resolver (sin fecha de
vencimiento); solo trae fecha cuando el motivo es `RETRASO`.

### GET `/api/sanciones` — Vista de gestión

Un custodio ve sanciones de su gestor. Un administrador ve todas. Para que un custodio vea
también las suyas como prestatario, debe usar `?mias=true`.

### POST `/api/sanciones` — Registro manual de un caso histórico/corregido

Requiere rol custodio o `ADMINISTRADOR_SISTEMA`. La devolución normal crea las sanciones aplicables automáticamente;
este endpoint sirve para registrar un caso anterior o corregido. El usuario afectado se deriva
del préstamo, no se acepta arbitrariamente en el body.

#### Request

```json
{
  "prestamo_id": 42,
  "motivo": "DANIO",
  "detalle": "Se registró el daño al revisar la devolución."
}
```

`motivo` acepta `RETRASO`, `DANIO` o `PERDIDA`; `detalle` es obligatorio. Para retraso, el
préstamo debe estar vencido y el bloqueo dura 72 horas desde la devolución. Daño requiere que el
préstamo esté devuelto y el recurso en `MANTENIMIENTO`; pérdida requiere un recurso en `BAJA`.
Para corregir un caso histórico, también acepta `MANTENIMIENTO` y lo mueve a `BAJA`.

### PATCH `/api/sanciones/{id}/levantar` — Registrar resolución

Requiere ser custodio del gestor del préstamo, o `ADMINISTRADOR_SISTEMA` (sin esa
restricción de gestor). No elimina el registro: añade un evento con
quién resolvió, cuándo y el detalle. Los retrasos no se pueden levantar antes de sus 72 horas.

#### Reparación

```json
{ "detalle": "Se reemplazó la pieza y se probó el equipo." }
```

Al resolver `DANIO`, el recurso pasa de `MANTENIMIENTO` a `DISPONIBLE`.

#### Reposición por pérdida

```json
{
  "detalle": "Se recibió el ejemplar de reposición y se dio de alta en inventario.",
  "recurso_reposicion_id": 57
}
```

La reposición debe existir en inventario, estar disponible y tener el mismo gestor y tipo que
el recurso perdido. Un mismo ejemplar no puede usarse como reposición de más de una sanción.
El original permanece en `BAJA` después de la reposición; el nuevo ejemplar sigue disponible en el inventario. `monto`
queda sin asignar (`null`): no hay regla acordada para calcular multas ni integración de pagos.

Las sanciones admiten una fila por motivo y préstamo (`UNIQUE(prestamo_id, motivo)`), para poder
registrar, por ejemplo, retraso y daño a la vez. Si vence una sanción temporal, se marca cerrada
al siguiente acceso al módulo o al comprobar el bloqueo; ese vencimiento también queda en el
historial.

---

### GET `/api/prestamos` — Listar préstamos

Requiere autenticación. Dos modos, combinables:

| Param | Tipo | Efecto |
|---|---|---|
| `mios` | boolean | `true`: solo los préstamos donde el usuario autenticado es el prestatario (cualquier rol) |
| `estado` | enum `EstadoPrestamo` | Filtra por estado. Sin `mios=true`, solo lo puede usar un custodio (ve los préstamos de todos) |

Sin `mios=true`, un usuario que no sea custodio recibe `403`. `mios=true` y `estado` se pueden combinar (ej. `?mios=true&estado=ACTIVO`).

#### Response `200`

Un array de `PrestamoPublico` (`[]` si no hay coincidencias).

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | Pide préstamos de otros usuarios (sin `mios=true`) sin ser custodio |
| `422` | `estado` no es un valor válido del enum |

---

## Anexo RF6 — Historial y Reportes

> Plan completo en `docs/plan-reportes-rf6.md`. Este anexo documenta solo el **nivel 1**
> (lo mínimo que pide RF6); el nivel 2 (solicitudes, reservas, usuarios más activos) se
> agrega aquí si se implementa.

Todo `/api/reportes/*` requiere rol `ADMINISTRADOR_SISTEMA`, excepto el historial por
recurso (`GET /api/reportes/recursos/{codigo}/historial`), que también admite
`CUSTODIO_CE`/`CUSTODIO_INFRA` para los recursos de su propio gestor. El historial de
usuario (`GET /api/historial`) lo ve el propio usuario, o el administrador por el
`codigo` de cualquier otro usuario.

**Regla única de "atrasado"** (aplica a los 4 endpoints de este anexo): un préstamo está
atrasado si `estado IN (ACTIVO, ATRASADO)` y `fecha_limite < ahora`. El estado `ATRASADO`
guardado en BD no es fiable todavía porque nada invoca `marcar_prestamos_atrasados()`.

### GET `/api/historial` — Historial de préstamos

Requiere autenticación.

| Param | Tipo | Defecto | Efecto |
|---|---|---|---|
| `codigo` | string | usuario autenticado | Código del usuario a consultar; ver reglas de acceso abajo |
| `estado` | enum `EstadoPrestamo` | todos | Filtro opcional |
| `limite` | int (1–100) | 20 | Tamaño de página |
| `offset` | int (≥ 0) | 0 | Desplazamiento |

Sin `codigo`, ve el propio historial. Con `codigo`, solo si el autenticado es
`ADMINISTRADOR_SISTEMA`; cualquier otro caso es `403`. Si `codigo` no corresponde a ningún
usuario, `404`.

> **Convención de paginación:** primer endpoint de la API con paginación real — fija
> `?limite/?offset` (ver nota de la Sección 6).

#### Response `200`

```json
{
  "total": 12,
  "limite": 20,
  "offset": 0,
  "items": [
    {
      "prestamo_id": 31,
      "recurso": { "id": 3, "codigo": "LIB-003", "nombre": "Clean Code", "tipo_recurso": "LIBRO" },
      "tipo_prestamo": "SIMPLE",
      "modalidad_uso": "RETIRO_TEMPORAL",
      "estado": "DEVUELTO",
      "fecha_entrega": "2026-10-02T15:10:00Z",
      "fecha_limite": "2026-10-09T15:10:00Z",
      "fecha_devolucion": "2026-10-08T11:00:00Z",
      "dias_atraso": 0
    }
  ]
}
```

`dias_atraso`: si ya se devolvió, días entre `fecha_limite` y `fecha_devolucion` (`0` si fue
a tiempo); si sigue sin devolverse, días entre `fecha_limite` y ahora (`0` si no venció).

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | Se pasó `codigo` y el autenticado no es `ADMINISTRADOR_SISTEMA` |
| `404` | `codigo` no corresponde a ningún usuario |
| `422` | `estado`, `limite` u `offset` inválidos o fuera de rango |

### GET `/api/reportes/recursos/{codigo}/historial` — Historial de un recurso

Requiere rol `ADMINISTRADOR_SISTEMA`, `CUSTODIO_CE` o `CUSTODIO_INFRA`. El administrador
ve cualquier recurso; cada custodio, solo los de su propio gestor (misma regla que
`POST`/`PUT /api/recursos`, vía `Usuario.puede_gestionar`). Simétrico al historial por
usuario, pero por recurso: todos los préstamos de ese ítem del inventario, el más
reciente primero, con si cada devolución volvió dañada o perdida (y cuándo, vía
`fecha_devolucion`).

| Param | Tipo | Defecto | Efecto |
|---|---|---|---|
| `limite` | int (1–100) | 20 | Tamaño de página |
| `offset` | int (≥ 0) | 0 | Desplazamiento |

#### Response `200`

```json
{
  "recurso": { "id": 3, "codigo": "LIB-003", "nombre": "Clean Code", "tipo_recurso": "LIBRO", "estado": "MANTENIMIENTO" },
  "total": 2,
  "limite": 20,
  "offset": 0,
  "items": [
    {
      "prestamo_id": 31,
      "prestatario": { "id": 7, "codigo": "EST-007", "nombres": "Ana Flores" },
      "tipo_prestamo": "SIMPLE",
      "modalidad_uso": "RETIRO_TEMPORAL",
      "estado": "DEVUELTO",
      "fecha_entrega": "2026-10-02T15:10:00Z",
      "fecha_limite": "2026-10-09T15:10:00Z",
      "fecha_devolucion": "2026-10-08T11:00:00Z",
      "condicion_entrega": "Buen estado",
      "condicion_devolucion": "Tapa rota",
      "danado": true,
      "perdido": false
    }
  ]
}
```

`danado`/`perdido` reflejan lo que el custodio marcó al registrar la devolución
(`POST /api/prestamos/{id}/devolucion`); en un préstamo todavía activo son siempre `false`.

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | El autenticado no tiene ninguno de los 3 roles, o es custodio de un gestor distinto al del recurso |
| `404` | `codigo` no corresponde a ningún recurso |
| `422` | `limite` u `offset` fuera de rango |

### GET `/api/reportes/inventario` — Reporte de inventario

Requiere rol `ADMINISTRADOR_SISTEMA`. Sin parámetros: es una foto del inventario al momento
de la consulta.

#### Response `200`

```json
{
  "total_recursos": 42,
  "por_tipo": { "LIBRO": 25, "DEPORTIVO": 10, "ACADEMICO": 7 },
  "por_estado": { "DISPONIBLE": 30, "RESERVADO": 2, "PRESTADO": 8, "MANTENIMIENTO": 2, "BAJA": 0 },
  "por_gestor": { "CENTRO_ESTUDIANTES": 35, "INFRAESTRUCTURA": 7 },
  "tipo_por_estado": {
    "LIBRO": { "DISPONIBLE": 18, "RESERVADO": 1, "PRESTADO": 5, "MANTENIMIENTO": 1, "BAJA": 0 },
    "DEPORTIVO": { "DISPONIBLE": 8, "RESERVADO": 1, "PRESTADO": 1, "MANTENIMIENTO": 0, "BAJA": 0 },
    "ACADEMICO": { "DISPONIBLE": 4, "RESERVADO": 0, "PRESTADO": 2, "MANTENIMIENTO": 1, "BAJA": 0 }
  }
}
```

Todas las claves de los enums aparecen siempre, aunque valgan `0`. `MANTENIMIENTO` incluye
recursos en reparación y `BAJA` incluye recursos retirados por pérdida. La causa detallada se
consulta en el historial de sanciones y no se desglosa en este resumen de reportes.

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | El usuario no es `ADMINISTRADOR_SISTEMA` |

### GET `/api/reportes/prestamos` — Reporte de préstamos

Requiere rol `ADMINISTRADOR_SISTEMA`.

| Param | Tipo | Defecto | Efecto |
|---|---|---|---|
| `desde` | fecha `YYYY-MM-DD` | sin límite | `fecha_entrega >= desde` |
| `hasta` | fecha `YYYY-MM-DD` | sin límite | `fecha_entrega <= hasta`, incluyendo todo ese día |
| `top` | int (1–20) | 5 | Tamaño de "más prestados" |
| `limite_atrasados` | int (1–200) | 50 | Tope de filas en la lista de atrasados |

#### Response `200`

```json
{
  "periodo": { "desde": "2026-09-01", "hasta": "2026-11-17" },
  "total_prestamos": 57,
  "por_estado": { "ACTIVO": 8, "ATRASADO": 3, "DEVUELTO": 46 },
  "por_tipo": { "SIMPLE": 40, "POR_CURSO": 14, "EXCEPCIONAL": 3 },
  "por_modalidad": { "EN_SITIO": 22, "RETIRO_TEMPORAL": 35 },
  "mas_prestados": [
    { "recurso_id": 3, "codigo": "LIB-003", "nombre": "Clean Code", "total": 9 }
  ],
  "distribucion_roles": { "ESTUDIANTE": 48, "DOCENTE": 6, "CUSTODIO": 2, "ADMINISTRADOR_SISTEMA": 1 },
  "garantias": { "retenidas": 4, "valor_retenido": "120.00" },
  "atrasados": {
    "total": 3,
    "items": [
      {
        "prestamo_id": 12,
        "recurso": { "id": 7, "codigo": "ACA-002", "nombre": "Osciloscopio" },
        "prestatario": { "id": 5, "codigo": "20230001", "nombres": "Ana Pérez" },
        "fecha_limite": "2026-11-10T18:00:00Z",
        "dias_atraso": 7
      }
    ]
  }
}
```

- `por_estado`, `por_tipo`, `por_modalidad`, `mas_prestados` y `garantias` respetan el rango
  `desde`/`hasta`. `atrasados` es una **foto actual** y lo ignora: un préstamo vencido sigue
  siendo un problema aunque se haya entregado fuera del periodo.
- `garantias.retenidas`: garantías con `devuelta=false` de préstamos aún no devueltos;
  `valor_retenido` es la suma de su `valor` (cadena decimal, igual que en `GarantiaPublica`).
- Sin rango, `periodo` devuelve `null` en ambos campos.
- `atrasados.items` ordena por más días de atraso primero; `atrasados.total` es el total
  real aunque `items` esté recortado por `limite_atrasados`.
- Expone datos personales mínimos del prestatario (id, código, nombres); no email ni roles.
- `distribucion_roles` cuenta cada préstamo **una sola vez**, incluso si el prestatario tiene
  varios roles: gana el rol menos común (`ADMINISTRADOR_SISTEMA > CUSTODIO (CE/Infra) > DOCENTE
  > ESTUDIANTE`). `CUSTODIO_CE` y `CUSTODIO_INFRA` se funden en la clave `CUSTODIO`. Respeta el
  rango `desde`/`hasta` igual que `por_estado`/`por_tipo`/`mas_prestados`.

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | El usuario no es `ADMINISTRADOR_SISTEMA` |
| `422` | `desde > hasta`, alguna fecha es futura, o algún parámetro con formato inválido |

### GET `/api/reportes/prestamos/evolucion` — Evolución de préstamos y devoluciones

Requiere rol `ADMINISTRADOR_SISTEMA`. Serie temporal para el gráfico de líneas de
"Actividad de préstamos" en Reportes.

| Param | Tipo | Defecto | Efecto |
|---|---|---|---|
| `desde` | fecha `YYYY-MM-DD` | hoy − 29 días | Inicio del rango (inclusive) |
| `hasta` | fecha `YYYY-MM-DD` | hoy | Fin del rango (inclusive) |

#### Response `200`

```json
{
  "granularidad": "dia",
  "periodo": { "desde": "2026-10-19", "hasta": "2026-11-17" },
  "puntos": [
    { "fecha": "2026-10-19", "prestamos": 3, "devoluciones": 1 },
    { "fecha": "2026-10-20", "prestamos": 0, "devoluciones": 2 }
  ]
}
```

- `granularidad`: `"dia"` si el rango pedido es de 62 días o menos; `"mes"` si es más largo
  (cada punto es el primer día del mes). Evita series kilométricas en rangos de "este año".
- `prestamos`: préstamos cuya `fecha_entrega` cae en ese bucket. `devoluciones`: préstamos cuya
  `fecha_devolucion` cae en ese bucket — **independiente** de cuándo se entregaron (un préstamo
  entregado antes de `desde` pero devuelto dentro del rango sí cuenta en `devoluciones`).
- `puntos` siempre incluye todos los buckets del rango, aunque valgan `0` en ambas series.

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | El usuario no es `ADMINISTRADOR_SISTEMA` |
| `422` | `desde > hasta`, alguna fecha es futura, o algún parámetro con formato inválido |

### GET `/api/reportes/resumen` — Resumen para Inicio y KPIs de Reportes

Requiere rol `ADMINISTRADOR_SISTEMA`. Endpoint liviano: alimenta tanto la tarjeta de Inicio
del administrador como los 4 indicadores de "Resumen general" en Reportes, en una sola
llamada (evita pedir `/reportes/inventario` solo por el conteo de recursos).

#### Response `200`

```json
{
  "total_usuarios": 24,
  "total_recursos": 42,
  "total_prestamos": 57,
  "prestamos_activos": 8,
  "prestamos_atrasados": 3
}
```

`prestamos_activos` incluye a los atrasados (todo préstamo no devuelto); `prestamos_atrasados`
es el subconjunto vencido. `total_prestamos` es histórico, sin filtro de fecha.

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | El usuario no es `ADMINISTRADOR_SISTEMA` |

### GET `/api/reportes/usuarios` — Reporte de usuarios

Requiere rol `ADMINISTRADOR_SISTEMA`. Sin parámetros: foto de las cuentas del sistema.

#### Response `200`

```json
{
  "total_usuarios": 24,
  "por_rol": {
    "ESTUDIANTE": 15,
    "DOCENTE": 5,
    "CUSTODIO_CE": 1,
    "CUSTODIO_INFRA": 1,
    "ADMINISTRADOR_SISTEMA": 2
  },
  "administradores": 2
}
```

`por_rol` cuenta filas de `usuario_rol`, no usuarios: alguien con dos roles suma en ambos, así
que la suma de `por_rol` puede superar `total_usuarios`.

| Código | Cuándo |
|---|---|
| `401` | Falta el token o es inválido/expiró |
| `403` | El usuario no es `ADMINISTRADOR_SISTEMA` |
