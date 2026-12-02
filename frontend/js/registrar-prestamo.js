if (!requireAuth()) throw new Error("sin sesión");

renderSidebar("custodio");

const cajaActivos = document.getElementById("lista-prestamos-activos");
const buscarActivos = document.getElementById("buscar-activos");
const cajaReservas = document.getElementById("lista-reservas-cola");

let prestamosActivos = [];
let reservasCola = [];

async function init() {
    await Promise.all([cargarPrestamosActivos(), cargarReservasCola()]);
}

async function cargarPrestamosActivos() {
    showLoading(cajaActivos, 6);
    try {
        prestamosActivos = await api.get("/prestamos?estado=ACTIVO");
        pintarActivos();
    } catch (e) {
        showError(cajaActivos, e.message, 6);
    }
}

function pintarActivos() {
    const texto = buscarActivos.value.toLowerCase();
    const filtrados = prestamosActivos.filter((p) => {
        const nombre = p.recurso ? p.recurso.nombre : "";
        const codigo = p.recurso ? p.recurso.codigo : "";
        return (
            nombre.toLowerCase().includes(texto) ||
            codigo.toLowerCase().includes(texto) ||
            String(p.prestatario_id).includes(texto)
        );
    });
    const filas = filtrados.map(filaPrestamoActivo).join("");
    cajaActivos.innerHTML = filas || `<tr><td colspan="6"><div class="estado-vacio">No hay préstamos activos en este momento.</div></td></tr>`;
}

function filaPrestamoActivo(p) {
    const nombre = p.recurso ? p.recurso.nombre : `Recurso #${p.recurso_id}`;
    const codigo = p.recurso ? p.recurso.codigo : "";
    const iniciales = String(p.prestatario_id).slice(0, 2);

    return `
    <tr id="prestamo-${esc(p.id)}">
        <td><b>${esc(nombre)}</b><div class="sub">${esc(codigo)}</div></td>
        <td><div class="who-cell"><span class="avatar">${esc(iniciales)}</span>ID ${esc(p.prestatario_id)}</div></td>
        <td>${esc(formatearFechaCorta(p.fecha_entrega))}</td>
        <td>${esc(formatearFechaCorta(p.fecha_limite))}</td>
        <td>${badgePrestamo(p.estado)}</td>
        <td><button type="button" class="btn btn-danger-ghost btn-sm btn-devolver" data-id="${esc(p.id)}">Registrar devolución</button></td>
    </tr>
    <tr class="fila-devolucion" data-id="${esc(p.id)}" hidden>
        <td colspan="6">
            <form class="fila-doble" style="align-items:flex-end;flex-wrap:wrap;">
                <label class="field" style="flex:1;">Comentario de devolución
                    <input type="text" name="condicion_devolucion" placeholder="Opcional">
                </label>
                <label class="field">Resultado
                    <select name="resultado">
                        <option value="OK">En buen estado</option>
                        <option value="DANADO">Dañado</option>
                        <option value="PERDIDO">Perdido</option>
                    </select>
                </label>
                <button type="button" class="btn btn-ghost btn-sm btn-cancelar-devolucion">Cancelar</button>
                <button type="submit" class="btn btn-primary btn-sm">Confirmar devolución</button>
            </form>
            <div class="alert-danger form-error-msg" hidden></div>
        </td>
    </tr>`;
}

function formatearFechaCorta(texto) {
    const [anio, mes, dia] = String(texto).slice(0, 10).split("-").map(Number);
    return new Date(anio, mes - 1, dia).toLocaleDateString("es-PE", { day: "numeric", month: "short" });
}

// --- Reservas por atender (GET /reservas, cola del custodio) ----------------

async function cargarReservasCola() {
    showLoading(cajaReservas, 5);
    try {
        reservasCola = await api.get("/reservas");
        pintarReservasCola();
    } catch (e) {
        showError(cajaReservas, e.message, 5);
    }
}

function pintarReservasCola() {
    renderList(cajaReservas, reservasCola, filaReservaCola, "No hay reservas por atender.", 5);
}

// Mismo criterio que solicitudes.js: no se le pide la modalidad al custodio,
// se infiere del tipo de préstamo/recurso para no sumar un campo más al form.
function modalidadParaEntrega(tipoPrestamo, tipoRecurso) {
    return tipoPrestamo === "EXCEPCIONAL" || tipoRecurso === "LIBRO" ? "RETIRO_TEMPORAL" : "EN_SITIO";
}

function filaReservaCola(r) {
    const recurso = r.recurso || {};
    const nombre = recurso.nombre || `Recurso #${r.recurso_id}`;
    const iniciales = String(r.usuario_id).slice(0, 2);
    const cuando = r.estado === "CONFIRMADA"
        ? `Recoger antes de ${esc(formatearFechaCorta(r.fecha_limite_recogida))}`
        : `${esc(formatearFechaCorta(r.fecha))} · ${esc(r.franja)}`;

    let accion = "";
    if (r.estado === "PENDIENTE") {
        accion = `<button type="button" class="btn btn-primary btn-sm btn-confirmar-reserva" data-id="${esc(r.id)}">Confirmar</button>`;
    } else if (r.estado === "CONFIRMADA") {
        accion = `<button type="button" class="btn btn-primary btn-sm btn-entregar-reserva" data-id="${esc(r.id)}">Registrar entrega</button>`;
    }

    // SIMPLE es el único tipo válido para LIBRO/DEPORTIVO (invariantes.py); para
    // ACADEMICO hay que preguntarle al custodio porque la reserva no guarda el
    // tipo con el que se creó (no se persiste en la tabla, ver docs/01-sdd.md §4.3).
    const campoTipo = recurso.tipo_recurso === "ACADEMICO"
        ? `<label class="field">Tipo de préstamo
            <select name="tipo_prestamo" required>
                <option value="POR_CURSO">Por curso</option>
                <option value="EXCEPCIONAL">Excepcional</option>
            </select>
        </label>`
        : "";

    return `
    <tr id="reserva-${esc(r.id)}">
        <td><b>${esc(nombre)}</b><div class="sub">${esc(recurso.codigo || "")}</div></td>
        <td><div class="who-cell"><span class="avatar">${esc(iniciales)}</span>ID ${esc(r.usuario_id)}</div></td>
        <td>${cuando}</td>
        <td>${badgeReserva(r.estado)}</td>
        <td>${accion}</td>
    </tr>
    <tr class="fila-entrega" data-id="${esc(r.id)}" hidden>
        <td colspan="5">
            <form class="fila-doble" style="align-items:flex-end;flex-wrap:wrap;">
                ${campoTipo}
                <button type="button" class="btn btn-ghost btn-sm btn-cancelar-entrega">Cancelar</button>
                <button type="submit" class="btn btn-primary btn-sm">Confirmar entrega</button>
            </form>
            <div class="alert-danger form-error-msg" hidden></div>
        </td>
    </tr>`;
}

cajaReservas.addEventListener("click", async (evento) => {
    const btnConfirmar = evento.target.closest(".btn-confirmar-reserva");
    if (btnConfirmar) {
        if (!confirm("¿Confirmar esta reserva? Empieza a correr el plazo de 72 horas para recogerla.")) return;
        btnConfirmar.disabled = true;
        try {
            await api.post(`/reservas/${btnConfirmar.dataset.id}/confirmar`, {});
            await cargarReservasCola();
        } catch (e) {
            alert(e.message);
            btnConfirmar.disabled = false;
        }
        return;
    }

    const btnEntregar = evento.target.closest(".btn-entregar-reserva");
    if (btnEntregar) {
        cajaReservas.querySelector(`.fila-entrega[data-id="${btnEntregar.dataset.id}"]`).hidden = false;
        return;
    }

    const btnCancelar = evento.target.closest(".btn-cancelar-entrega");
    if (btnCancelar) {
        btnCancelar.closest(".fila-entrega").hidden = true;
    }
});

cajaReservas.addEventListener("submit", async (evento) => {
    const fila = evento.target.closest(".fila-entrega");
    if (!fila) return;
    evento.preventDefault();

    const reserva = reservasCola.find((r) => r.id === Number(fila.dataset.id));
    if (!reserva) return;

    const form = evento.target;
    const datos = formValues(form);
    const tipoPrestamo = datos.tipo_prestamo || "SIMPLE";
    const btn = form.querySelector('button[type="submit"]');
    const errorDiv = fila.querySelector(".form-error-msg");

    setBusy(btn, true, "Registrando...");
    showFormError(errorDiv, "");

    try {
        await api.post("/prestamos", {
            recurso_id: reserva.recurso_id,
            prestatario_id: reserva.usuario_id,
            reserva_id: reserva.id,
            tipo_prestamo: tipoPrestamo,
            modalidad_uso: modalidadParaEntrega(tipoPrestamo, reserva.recurso ? reserva.recurso.tipo_recurso : ""),
        });
        await Promise.all([cargarReservasCola(), cargarPrestamosActivos()]);
    } catch (e) {
        showFormError(errorDiv, e.message || "Error al registrar la entrega.");
        setBusy(btn, false);
    }
});

buscarActivos.addEventListener("input", pintarActivos);

// "Dañado"/"Perdido" sin explicación dejan un hueco en el historial de RF6
// (el badge de incidencia aparece sin ningún motivo): si el resultado no es
// "En buen estado", el comentario pasa de opcional a obligatorio.
cajaActivos.addEventListener("change", (evento) => {
    const select = evento.target.closest("select[name=resultado]");
    if (!select) return;
    const input = select.closest("form").querySelector("input[name=condicion_devolucion]");
    const esIncidencia = select.value !== "OK";
    input.required = esIncidencia;
    input.placeholder = esIncidencia
        ? select.value === "PERDIDO"
            ? "Contá qué pasó (obligatorio)"
            : "Describí el daño: qué parte, qué tan grave (obligatorio)"
        : "Opcional";
});

cajaActivos.addEventListener("click", (evento) => {
    const btnDevolver = evento.target.closest(".btn-devolver");
    if (btnDevolver) {
        cajaActivos.querySelector(`.fila-devolucion[data-id="${btnDevolver.dataset.id}"]`).hidden = false;
        return;
    }
    const btnCancelar = evento.target.closest(".btn-cancelar-devolucion");
    if (btnCancelar) {
        btnCancelar.closest(".fila-devolucion").hidden = true;
    }
});

cajaActivos.addEventListener("submit", async (evento) => {
    const fila = evento.target.closest(".fila-devolucion");
    if (!fila) return;
    evento.preventDefault();

    const form = evento.target;
    const datos = formValues(form);
    const btn = form.querySelector('button[type="submit"]');
    const errorDiv = fila.querySelector(".form-error-msg");

    setBusy(btn, true, "Registrando...");
    showFormError(errorDiv, "");

    try {
        await api.post(`/prestamos/${fila.dataset.id}/devolucion`, {
            condicion_devolucion: datos.condicion_devolucion,
            danado: datos.resultado === "DANADO",
            perdido: datos.resultado === "PERDIDO",
        });
        await cargarPrestamosActivos();
    } catch (e) {
        showFormError(errorDiv, e.message || "Error al registrar la devolución.");
        setBusy(btn, false);
    }
});

init();
