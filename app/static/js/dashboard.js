// Estado centralizado de todos los filtros del dashboard
const state = {
    movId: "",
    gerente: "",
    sucursal: "",
    marca: "",
    canal: "",
    articulo: "",
    year: "ALL",
    month: "ALL",
};

// Formateadores numéricos y de moneda
const fmtMoney = (n) =>
    Number(n || 0).toLocaleString("es-MX", {
        style: "currency",
        currency: "MXN",
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    });

const fmtNum = (n) =>
    Number(n || 0).toLocaleString("es-MX", {
        minimumFractionDigits: 0,
        maximumFractionDigits: 2,
    });

// Escapa caracteres especiales para selectores CSS y atributos HTML
function escapeAttr(val) {
    return String(val ?? "")
        .replace(/&/g, "&amp;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
}

function escapeCssId(val) {
    if (window.CSS && typeof window.CSS.escape === "function") {
        return window.CSS.escape(String(val ?? ""));
    }
    return String(val ?? "").replace(/([^a-zA-Z0-9_-])/g, "\\$1");
}

function getEstatusBO(dias) {
    const d = Number(dias || 0);
    if (d <= 90) {
        return { texto: "Revisar", clase: "badge-estatus--revisar" };
    }
    if (d <= 150) {
        return { texto: "Revisar anticipo", clase: "badge-estatus--anticipo" };
    }
    return { texto: "Revisión urgente", clase: "badge-estatus--urgente" };
}

function renderEstatusBadge(dias) {
    const est = getEstatusBO(dias);
    return `<span class="badge-estatus ${est.clase}">${escapeAttr(est.texto)}</span>`;
}

// NIVEL 1 -> NIVEL 2: Expandir o contraer los pedidos de un Cliente
function toggleClient(clientId, rowElement) {
    const isExpanded = rowElement.classList.toggle("expanded");
    const icon = rowElement.querySelector(".toggle-icon");
    if (icon) icon.textContent = isExpanded ? "−" : "+";

    const safeClientId = escapeCssId(clientId);
    const orders = document.querySelectorAll(
        `.matrix-row-order[data-parent-client="${safeClientId}"]`
    );

    orders.forEach((orderRow) => {
        if (isExpanded) {
            orderRow.style.display = "table-row";
        } else {
            // Al colapsar el cliente, ocultamos sus pedidos y reseteamos su estado expandido
            orderRow.style.display = "none";
            orderRow.classList.remove("expanded");
            const orderIcon = orderRow.querySelector(".toggle-icon");
            if (orderIcon) orderIcon.textContent = "+";
        }
    });

    // Si se contrae el cliente, ocultamos también todas las partidas hijas
    if (!isExpanded) {
        const items = document.querySelectorAll(
            `.matrix-row-item[data-parent-client="${safeClientId}"]`
        );
        items.forEach((itemRow) => {
            itemRow.style.display = "none";
        });
    }
}

// NIVEL 2 -> NIVEL 3: Expandir o contraer las partidas de un Pedido
function toggleOrder(orderId, event, rowElement) {
    // Evita que el clic burbujee hacia la fila del cliente padre
    if (event) event.stopPropagation();

    const isExpanded = rowElement.classList.toggle("expanded");
    const icon = rowElement.querySelector(".toggle-icon");
    if (icon) icon.textContent = isExpanded ? "−" : "+";

    const safeOrderId = escapeCssId(orderId);
    const items = document.querySelectorAll(
        `.matrix-row-item[data-parent-order="${safeOrderId}"]`
    );

    items.forEach((itemRow) => {
        itemRow.style.display = isExpanded ? "table-row" : "none";
    });
}

function fmtPct(ratio) {
    const val = Number(ratio);
    if (!Number.isFinite(val) || val === 0) return "0.00%";
    return `${(val * 100).toFixed(2)}%`;
}

window._partidasMatrizCache = [];

function renderMatrixRows(filas) {
    const tbody = document.getElementById("matrix-tbody");
    if (!tbody) return;

    window._partidasMatrizCache = [];
    if (typeof actualizarCuadroPartidaABC === "function") {
        actualizarCuadroPartidaABC(null);
    }

    if (!filas || !filas.length) {
        tbody.innerHTML = `
            <tr>
                <td colspan="11" class="text-center">Sin registros para los filtros seleccionados</td>
            </tr>
        `;
        return;
    }

    const clientesMap = new Map();

    filas.forEach((fila) => {
        const clienteId = String(fila.Cliente || "SIN-CLIENTE").trim() || "SIN-CLIENTE";
        const nombreCliente = String(fila.NombreCliente || "").trim() || clienteId;
        const pedidoId = String(fila.MovID || "SIN-MOVID").trim() || "SIN-MOVID";
        const tipoMov = String(fila.Mov || "").trim();
        const sucursal = String(fila.NombreSucursal || "").trim() || "-";

        const cant = Number(fila.CantidadPendiente ?? fila.Cantidad ?? 0) || 0;
        const imp = Number(fila.ImpNeto ?? fila.ImpBruto ?? 0) || 0;
        const anticipoFila = Number(fila["Anticipo Crédito"] ?? fila.Anticipo_Credito ?? 0) || 0;
        const obsRaw = fila.Observaciones ?? "";
        const obsFila = String(obsRaw).trim();
        const obsLimpia = ["", "nan", "none", "null", "undefined"].includes(obsFila.toLowerCase())
            ? ""
            : obsFila;
        const diasPartida = Math.max(0, Number(fila.DiasTranscurridos ?? 0) || 0);

        if (!clientesMap.has(clienteId)) {
            clientesMap.set(clienteId, {
                clienteId,
                nombreCliente,
                sucursales: new Set(),
                observaciones: new Set(),
                cantidad: 0,
                importe: 0,
                anticipo: 0,
                maxDias: 0,
                pedidos: new Map(),
            });
        }
        const cli = clientesMap.get(clienteId);
        if (sucursal !== "-") cli.sucursales.add(sucursal);
        if (obsLimpia) cli.observaciones.add(obsLimpia);
        cli.cantidad += cant;
        cli.importe += imp;
        cli.anticipo += anticipoFila;
        if (diasPartida > cli.maxDias) cli.maxDias = diasPartida;

        if (!cli.pedidos.has(pedidoId)) {
            cli.pedidos.set(pedidoId, {
                pedidoId,
                tipoMov,
                fecha: fila.FechaEmision || "-",
                sucursal,
                observaciones: "",
                cantidad: 0,
                importe: 0,
                anticipo: 0,
                maxDias: 0,
                partidas: [],
            });
        }
        const ped = cli.pedidos.get(pedidoId);
        if (obsLimpia && !ped.observaciones) {
            ped.observaciones = obsLimpia;
        }
        ped.cantidad += cant;
        ped.importe += imp;
        ped.anticipo += anticipoFila;
        if (diasPartida > ped.maxDias) ped.maxDias = diasPartida;
        ped.partidas.push({
            ...fila,
            _dias: diasPartida,
            _cant: cant,
            _imp: imp,
            _ant: anticipoFila,
            _obs: obsLimpia,
        });
    });

    const clientesOrdenados = [...clientesMap.values()].sort(
        (a, b) => b.importe - a.importe
    );

    const htmlRows = [];

    clientesOrdenados.forEach((cli) => {
        const sucursalLabel =
            cli.sucursales.size > 1
                ? "VARIAS"
                : ([...cli.sucursales][0] || "-");
        const pctCliente = cli.importe !== 0 ? cli.anticipo / cli.importe : 0;
        const obsCliente = [...cli.observaciones].join(" | ");

        htmlRows.push(`
            <tr class="matrix-row-client" data-client-id="${escapeAttr(cli.clienteId)}" onclick="toggleClient('${escapeAttr(cli.clienteId)}', this)">
                <td><span class="toggle-icon">+</span>${escapeAttr(cli.nombreCliente)}</td>
                <td class="text-center">${escapeAttr(cli.clienteId)}</td>
                <td class="text-center">-</td>
                <td>${escapeAttr(sucursalLabel)}</td>
                <td class="text-right">${fmtNum(cli.cantidad)}</td>
                <td class="text-right">${fmtMoney(cli.importe)}</td>
                <td class="text-right">${fmtMoney(cli.anticipo)}</td>
                <td class="text-right">${fmtPct(pctCliente)}</td>
                <td>${escapeAttr(obsCliente)}</td>
                <td class="text-center">${renderEstatusBadge(cli.maxDias)}</td>
                <td class="text-center">${fmtNum(cli.maxDias)}</td>
            </tr>
        `);

        const pedidosOrdenados = [...cli.pedidos.values()].sort(
            (a, b) => b.importe - a.importe
        );

        pedidosOrdenados.forEach((ped) => {
            const tituloPedido = ped.tipoMov
                ? `${ped.tipoMov}: ${ped.pedidoId}`
                : `Pedido: ${ped.pedidoId}`;
            const pctPedido = ped.importe !== 0 ? ped.anticipo / ped.importe : 0;

            htmlRows.push(`
                <tr class="matrix-row-order" data-parent-client="${escapeAttr(cli.clienteId)}" data-order-id="${escapeAttr(ped.pedidoId)}" onclick="toggleOrder('${escapeAttr(ped.pedidoId)}', event, this)" style="display: none;">
                    <td class="indent-level-2"><span class="toggle-icon">+</span>${escapeAttr(tituloPedido)}</td>
                    <td class="text-center">${escapeAttr(cli.clienteId)}</td>
                    <td class="text-center">${escapeAttr(ped.fecha)}</td>
                    <td>${escapeAttr(ped.sucursal)}</td>
                    <td class="text-right">${fmtNum(ped.cantidad)}</td>
                    <td class="text-right">${fmtMoney(ped.importe)}</td>
                    <td class="text-right">${fmtMoney(ped.anticipo)}</td>
                    <td class="text-right">${fmtPct(pctPedido)}</td>
                    <td>${escapeAttr(ped.observaciones || "")}</td>
                    <td class="text-center">${renderEstatusBadge(ped.maxDias)}</td>
                    <td class="text-center">${fmtNum(ped.maxDias)}</td>
                </tr>
            `);

            ped.partidas.forEach((part) => {
                const partidaIdx = window._partidasMatrizCache.length;
                window._partidasMatrizCache.push(part);

                const art = String(part.Articulo || "").trim();
                const linea = String(part.Linea || "").trim();
                const etiquetaPartida = linea ? `${art} · ${linea}` : art;
                const pctPartida = part._ant > 0 && part._imp !== 0 ? fmtPct(part._ant / part._imp) : "-";

                htmlRows.push(`
                    <tr class="matrix-row-item" data-partida-idx="${partidaIdx}" data-parent-client="${escapeAttr(cli.clienteId)}" data-parent-order="${escapeAttr(ped.pedidoId)}" style="display: none; cursor: pointer;">
                        <td class="indent-level-3">• ${escapeAttr(etiquetaPartida)}</td>
                        <td class="text-center">-</td>
                        <td class="text-center">-</td>
                        <td>${escapeAttr(part.NombreSucursal || "-")}</td>
                        <td class="text-right">${fmtNum(part._cant)}</td>
                        <td class="text-right">${fmtMoney(part._imp)}</td>
                        <td class="text-right">${part._ant > 0 ? fmtMoney(part._ant) : "-"}</td>
                        <td class="text-right">${pctPartida}</td>
                        <td>${escapeAttr(part._obs || "")}</td>
                        <td class="text-center">${renderEstatusBadge(part._dias)}</td>
                        <td class="text-center">${fmtNum(part._dias)}</td>
                    </tr>
                `);
            });
        });
    });

    let totalCantidad = 0;
    let totalImporte = 0;

    clientesOrdenados.forEach((cli) => {
        totalCantidad += cli.cantidad;
        totalImporte += cli.importe;
    });

    htmlRows.push(`
        <tr class="matrix-row-total" style="font-weight: 700;">
            <td>Total</td>
            <td class="text-center"></td>
            <td class="text-center"></td>
            <td></td>
            <td class="text-right">${fmtNum(totalCantidad)}</td>
            <td class="text-right">${fmtMoney(totalImporte)}</td>
            <td class="text-right"></td>
            <td class="text-right"></td>
            <td></td>
            <td class="text-center"></td>
            <td class="text-center"></td>
        </tr>
    `);

    tbody.innerHTML = htmlRows.join("");

    if (!tbody.dataset.partidaClickBound) {
        tbody.dataset.partidaClickBound = "1";
        tbody.addEventListener("click", (event) => {
            const rowItem = event.target.closest("tr.matrix-row-item");
            if (!rowItem || !tbody.contains(rowItem)) return;

            tbody.querySelectorAll("tr.matrix-row-item.partida-selected").forEach((tr) => {
                tr.classList.remove("partida-selected");
            });
            rowItem.classList.add("partida-selected");

            const idx = Number(rowItem.dataset.partidaIdx);
            const partidaData = Number.isInteger(idx) ? window._partidasMatrizCache[idx] : null;
            if (typeof actualizarCuadroPartidaABC === "function") {
                actualizarCuadroPartidaABC(partidaData || null);
            }
        });
    }
}

function poblarMovIds(movIds = []) {
    const datalist = document.getElementById("mov_id_list");
    if (!datalist) return;

    const listaLimpia = [...new Set(
        (movIds || [])
            .map((val) => String(val ?? "").trim())
            .filter(Boolean)
    )];

    datalist.innerHTML = listaLimpia
        .map((id) => `<option value="${escapeAttr(id)}"></option>`)
        .join("");
}

function poblarGerentes(gerentes = []) {
    const select = document.getElementById("gerente_select");
    if (!select) return;

    const valorActual = state.gerente || select.value || "";

    const listaLimpia = [...new Set(
        (gerentes || [])
            .map((val) => String(val ?? "").trim())
            .filter(Boolean)
    )];

    const opcionesHtml = [
        `<option value="">Todos</option>`,
        ...listaLimpia.map(
            (g) => `<option value="${escapeAttr(g)}">${escapeAttr(g)}</option>`
        ),
    ];

    select.innerHTML = opcionesHtml.join("");

    // Conserva la selección si sigue existiendo en las opciones
    if (valorActual && listaLimpia.includes(valorActual)) {
        select.value = valorActual;
    } else {
        select.value = "";
        state.gerente = "";
    }
}

function getSucursalesSeleccionadas() {
    const listEl = document.getElementById("sucursal_options_list");
    if (!listEl) return [];
    return Array.from(listEl.querySelectorAll('input[type="checkbox"]:checked'))
        .map((chk) => String(chk.value ?? "").trim())
        .filter(Boolean);
}

function actualizarTextoSucursalBtn(seleccionadas = []) {
    const labelEl = document.getElementById("sucursal_dropdown_label");
    if (!labelEl) return;

    if (!seleccionadas.length) {
        labelEl.textContent = "Todas";
    } else if (seleccionadas.length === 1) {
        labelEl.textContent = seleccionadas[0];
    } else {
        labelEl.textContent = `${seleccionadas.length} seleccionadas`;
    }
}

function poblarSucursales(sucursales = []) {
    const listEl = document.getElementById("sucursal_options_list");
    if (!listEl) return;

    const currentState = typeof state !== "undefined" && state ? state : null;
    const prevSeleccion = currentState && Array.isArray(currentState.sucursales)
        ? currentState.sucursales
        : getSucursalesSeleccionadas();

    const listaLimpia = [...new Set(
        (sucursales || [])
            .map((val) => String(val ?? "").trim())
            .filter(Boolean)
    )];

    const seleccionValida = prevSeleccion.filter((s) => listaLimpia.includes(s));

    listEl.innerHTML = listaLimpia
        .map((s) => {
            const checkedAttr = seleccionValida.includes(s) ? " checked" : "";
            return `
                <label class="multi-select-option">
                    <input type="checkbox" value="${escapeAttr(s)}"${checkedAttr}>
                    <span>${escapeAttr(s)}</span>
                </label>
            `;
        })
        .join("");

    if (currentState) {
        currentState.sucursales = seleccionValida;
        currentState.sucursal = seleccionValida.length > 0 ? seleccionValida.join(",") : "";
    }

    actualizarTextoSucursalBtn(seleccionValida);
}

function inicializarEventosSucursal() {
    const gerenteSelect = document.getElementById("gerente_select");
    const btn = document.getElementById("sucursal_dropdown_btn");
    const menu = document.getElementById("sucursal_dropdown_menu");
    const listEl = document.getElementById("sucursal_options_list");

    if (typeof state !== "undefined" && state && !Array.isArray(state.sucursales)) {
        state.sucursales = [];
    }

    if (btn && menu) {
        btn.addEventListener("click", (e) => {
            e.stopPropagation();
            const isHidden = menu.hasAttribute("hidden");
            if (isHidden) {
                menu.removeAttribute("hidden");
                btn.setAttribute("aria-expanded", "true");
            } else {
                menu.setAttribute("hidden", "");
                btn.setAttribute("aria-expanded", "false");
            }
        });

        document.addEventListener("click", (e) => {
            const wrapper = document.getElementById("sucursal_multiselect");
            if (wrapper && !wrapper.contains(e.target) && !menu.hasAttribute("hidden")) {
                menu.setAttribute("hidden", "");
                btn.setAttribute("aria-expanded", "false");
            }
        });
    }

    if (listEl) {
        listEl.addEventListener("change", async () => {
            const seleccionadas = getSucursalesSeleccionadas();

            if (typeof state !== "undefined" && state) {
                state.sucursales = seleccionadas;
                state.sucursal = seleccionadas.length > 0 ? seleccionadas.join(",") : "";
            }

            actualizarTextoSucursalBtn(seleccionadas);

            if (typeof actualizarDashboard === "function") {
                await actualizarDashboard();
            }
        });
    }

    if (gerenteSelect) {
        gerenteSelect.addEventListener("change", async () => {
            if (typeof state !== "undefined" && state) {
                state.gerente = gerenteSelect.value || "";
                state.sucursales = [];
                state.sucursal = "";
            }

            if (listEl) {
                listEl.querySelectorAll('input[type="checkbox"]').forEach((chk) => {
                    chk.checked = false;
                });
            }

            actualizarTextoSucursalBtn([]);

            if (typeof actualizarDashboard === "function") {
                await actualizarDashboard();
            }
        });
    }
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", inicializarEventosSucursal);
} else {
    inicializarEventosSucursal();
}

function poblarMarcas(marcas = []) {
    const select = document.getElementById("marca_select");
    if (!select) return;

    const valorActual = state.marca || select.value || "";

    const listaLimpia = [...new Set(
        (marcas || [])
            .map((val) => String(val ?? "").trim())
            .filter(Boolean)
    )];

    const opcionesHtml = [
        `<option value="">Todas</option>`,
        ...listaLimpia.map(
            (m) => `<option value="${escapeAttr(m)}">${escapeAttr(m)}</option>`
        ),
    ];

    select.innerHTML = opcionesHtml.join("");

    if (valorActual && listaLimpia.includes(valorActual)) {
        select.value = valorActual;
    } else {
        select.value = "";
        state.marca = "";
    }
}

function poblarArticulos(articulos = []) {
    const select = document.getElementById("articulo_select");
    if (!select) return;

    const valorActual = state.articulo || select.value || "";

    const permitidos = ["Cable", "No Cable"];
    const listaLimpia = [...new Set(
        (articulos || [])
            .map((val) => String(val ?? "").trim())
            .filter((val) => permitidos.includes(val))
    )];

    const opcionesFinales = listaLimpia.length ? listaLimpia : permitidos;

    const opcionesHtml = [
        `<option value="">Todos</option>`,
        ...opcionesFinales.map(
            (a) => `<option value="${escapeAttr(a)}">${escapeAttr(a)}</option>`
        ),
    ];

    select.innerHTML = opcionesHtml.join("");

    if (valorActual && opcionesFinales.includes(valorActual)) {
        select.value = valorActual;
    } else {
        select.value = "";
        state.articulo = "";
    }
}

const NOMBRES_MES = {
    1: "Ene",
    2: "Feb",
    3: "Mar",
    4: "Abr",
    5: "May",
    6: "Jun",
    7: "Jul",
    8: "Ago",
    9: "Sep",
    10: "Oct",
    11: "Nov",
    12: "Dic",
};

function poblarAnios(anios = []) {
    const container = document.getElementById("year-selector");
    if (!container) return;

    const anioActual = String(state.year || "ALL");
    const listaAnios = [...new Set(
        (anios || [])
            .map((a) => String(a ?? "").trim())
            .filter((a) => /^\d{4}$/.test(a))
    )].sort((a, b) => Number(a) - Number(b));

    const botonesHtml = [
        `<span class="period-label">Año:</span>`,
        `<button type="button" class="seg-btn${anioActual === "ALL" ? " active" : ""}" data-year="ALL">Todos</button>`,
        ...listaAnios.map(
            (anio) =>
                `<button type="button" class="seg-btn${anioActual === anio ? " active" : ""}" data-year="${escapeAttr(anio)}">${escapeAttr(anio)}</button>`
        ),
    ];

    container.innerHTML = botonesHtml.join("");
}

function poblarMeses(meses = []) {
    const container = document.getElementById("month-selector");
    if (!container) return;

    const mesesValidos = [...new Set(
        (meses || [])
            .map((m) => Number(m))
            .filter((m) => Number.isInteger(m) && m >= 1 && m <= 12)
    )].sort((a, b) => a - b);

    // Si el mes seleccionado ya no existe para el año elegido, volver a "ALL"
    if (state.month && state.month !== "ALL" && !mesesValidos.includes(Number(state.month))) {
        state.month = "ALL";
    }

    const mesActual = String(state.month || "ALL");

    const botonesHtml = [
        `<span class="period-label">Mes:</span>`,
        `<button type="button" class="seg-btn${mesActual === "ALL" ? " active" : ""}" data-month="ALL">Todos</button>`,
        ...mesesValidos.map(
            (numMes) =>
                `<button type="button" class="seg-btn${mesActual === String(numMes) ? " active" : ""}" data-month="${numMes}">${NOMBRES_MES[numMes]}</button>`
        ),
    ];

    container.innerHTML = botonesHtml.join("");
}

function actualizarCuadroPartidaABC(fila = null) {
    const elGral = document.getElementById("abc_gral_val");
    const elSuc = document.getElementById("abc_suc_val");
    const elOc = document.getElementById("oc_relacionada_val");

    if (!fila) {
        if (elGral) elGral.textContent = "-";
        if (elSuc) elSuc.textContent = "-";
        if (elOc) elOc.textContent = "-";
        return;
    }

    const abcGral = String(fila.ABCGral ?? fila.ABC_Gral ?? "").trim();
    const abcSuc = String(fila.ABCSuc ?? fila.ABC_Suc ?? "").trim();

    // Pendiente de query SQL: cuando exista la columna, aparecerá aquí; mientras tanto queda en "-"
    const ocRel = String(
        fila.OCRelacionada ?? fila.OC_Relacionada ?? fila["OC Relacionada"] ?? ""
    ).trim();

    if (elGral) elGral.textContent = abcGral || "-";
    if (elSuc) elSuc.textContent = abcSuc || "-";
    if (elOc) elOc.textContent = ocRel || "-";
}

// Consulta /api/backorder con el estado actual de filtros y refresca KPIs + matriz
async function actualizarDashboard() {
    const sucursalesActivas =
        typeof state !== "undefined" && state && Array.isArray(state.sucursales) && state.sucursales.length > 0
            ? state.sucursales.join(",")
            : (typeof state !== "undefined" && state && state.sucursal ? state.sucursal : "ALL");

    const params = new URLSearchParams({
        sucursal: sucursalesActivas,
        gerente_regional: (typeof state !== "undefined" && state && state.gerente) || "",
        canal_agente: (typeof state !== "undefined" && state && state.canal) || "ALL",
        mov_id: (typeof state !== "undefined" && state && state.movId) || "",
        marca: (typeof state !== "undefined" && state && state.marca) || "",
        linea: (typeof state !== "undefined" && state && state.linea) || "ALL",
        articulo: (typeof state !== "undefined" && state && state.articulo) || "ALL",
        year: (typeof state !== "undefined" && state && state.year) || "ALL",
        month: (typeof state !== "undefined" && state && state.month) || "ALL",
        busqueda: "",
        limite: "500",
    });

    try {
        const resp = await fetch(`/api/backorder?${params.toString()}`);
        if (!resp.ok) {
            console.error("Error al consultar /api/backorder:", resp.status);
            return;
        }

        const data = await resp.json();
        const kpis = data.kpis || {};

        const anticipoPorPedido = new Map();
        const conteoSucursales = new Map();

        (data.filas || []).forEach((fila) => {
            const movId = String(fila.MovID || "").trim();
            const ant = Number(fila["Anticipo Crédito"] ?? fila.Anticipo_Credito ?? 0) || 0;
            if (ant > 0) {
                const clave = movId || `__fila_${anticipoPorPedido.size}`;
                anticipoPorPedido.set(clave, (anticipoPorPedido.get(clave) || 0) + ant);
            }

            const suc = String(fila.NombreSucursal || "").trim();
            if (suc && suc !== "-") {
                conteoSucursales.set(suc, (conteoSucursales.get(suc) || 0) + 1);
            }
        });

        const totalAnticipoCalculado = [...anticipoPorPedido.values()].reduce(
            (acc, val) => acc + val,
            0
        );

        let sucursalPrincipal = "-";
        let maxFreqSuc = 0;
        conteoSucursales.forEach((freq, suc) => {
            if (freq > maxFreqSuc) {
                maxFreqSuc = freq;
                sucursalPrincipal = suc;
            }
        });

        const gerenteFila = (data.filas || [])
            .map((f) => String(f.GerenteRegional || "").trim())
            .find((g) => g !== "" && g !== "-");

        const elImporte = document.getElementById("kpi-importe");
        const elAnticipo = document.getElementById("kpi-anticipo");
        const elSucursal = document.getElementById("kpi-sucursal");
        const elGerente = document.getElementById("kpi-gerente");
        const elPedidos = document.getElementById("kpi-pedidos");
        const elDias = document.getElementById("kpi-dias");

        if (elImporte) elImporte.textContent = fmtMoney(kpis.total_importe);
        if (elAnticipo) {
            const valorAnticipo = kpis.total_anticipo ?? totalAnticipoCalculado;
            elAnticipo.textContent = fmtMoney(valorAnticipo);
        }
        if (elSucursal) {
            elSucursal.textContent = kpis.sucursal_principal || sucursalPrincipal;
        }
        if (elGerente) {
            elGerente.textContent = kpis.gerente_regional || gerenteFila || "-";
        }
        if (elPedidos) elPedidos.textContent = `${fmtNum(kpis.total_pedidos)} Pedidos`;
        if (elDias) {
            const diasVal = Number(kpis.promedio_dias_bo ?? 0) || 0;
            elDias.textContent = `${diasVal.toFixed(1)} Días`;
        }

        const elPedidosEliminados = document.getElementById("kpi-pedidos-eliminados");
        const elReduccionImporte = document.getElementById("kpi-reduccion-importe");
        const reduccionBO = data.reduccion_backorder || {};

        if (elPedidosEliminados) {
            const eliminados = Number(reduccionBO.pedidos_eliminados ?? 0) || 0;
            elPedidosEliminados.textContent = `${fmtNum(eliminados)} Pedidos`;
        }
        if (elReduccionImporte) {
            const redImp = Number(reduccionBO.reduccion_importe ?? 0) || 0;
            elReduccionImporte.textContent = fmtMoney(redImp);
        }

        poblarMovIds(data.opciones?.mov_ids || []);
        poblarGerentes(data.opciones?.gerentes || []);
        poblarSucursales(data.opciones?.sucursales || []);
        poblarMarcas(data.opciones?.marcas || []);
        poblarArticulos(data.opciones?.articulos || []);
        poblarAnios(data.opciones?.anios || []);
        poblarMeses(data.opciones?.meses || []);
        renderMatrixRows(data.filas || []);
    } catch (err) {
        console.error("Fallo de red al actualizar el dashboard:", err);
    }
}

function limpiarFiltros() {
    // 1. Restablecer el estado centralizado a sus valores iniciales
    state.movId = "";
    state.gerente = "";
    state.sucursales = [];
    state.sucursal = "";
    state.marca = "";
    state.canal = "";
    state.articulo = "";
    state.year = "ALL";
    state.month = "ALL";
    

    const sucursalListEl = document.getElementById("sucursal_options_list");
    if (sucursalListEl) {
        sucursalListEl.querySelectorAll('input[type="checkbox"]').forEach((chk) => {
            chk.checked = false;
        });
    }

    if (typeof actualizarTextoSucursalBtn === "function") {
        actualizarTextoSucursalBtn([]);
    }

    // 2. Limpiar los inputs y selects visibles en el DOM
    const movIdInput = document.getElementById("mov_id_input");
    if (movIdInput) movIdInput.value = "";

    const gerenteSelect = document.getElementById("gerente_select");
    if (gerenteSelect) gerenteSelect.value = "";

    const sucursalSelect = document.getElementById("sucursal_select");
    if (sucursalSelect) sucursalSelect.value = "";

    const marcaSelect = document.getElementById("marca_select");
    if (marcaSelect) marcaSelect.value = "";

    const canalSelect = document.getElementById("canal_select");
    if (canalSelect) canalSelect.value = "";

    const articuloSelect = document.getElementById("articulo_select");
    if (articuloSelect) articuloSelect.value = "";

    // 3. Restablecer botones segmentados de Año y Mes a "ALL" (si existen)
    document.querySelectorAll("#year-selector .seg-btn").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.year === "ALL");
    });

    document.querySelectorAll("#month-selector .seg-btn").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.month === "ALL");
    });

    // 4. Volver a consultar /api/backorder con todos los datos
    actualizarDashboard();
}

// Conecta todos los controles de la UI al estado y dispara la actualización
function bindControls() {
    document.getElementById("sucursal_select")?.addEventListener("change", (e) => {
        state.sucursal = e.target.value;
        actualizarDashboard();
    });

    document.getElementById("canal_select")?.addEventListener("change", (e) => {
        state.canal = e.target.value;
        actualizarDashboard();
    });

    const movIdInput = document.getElementById("mov_id_input");
    if (movIdInput) {
        let movIdTimer = null;

        const aplicarFiltroMovId = () => {
            const valor = movIdInput.value.trim();
            if (state.movId === valor) return;
            state.movId = valor;
            actualizarDashboard();
        };

        movIdInput.addEventListener("input", () => {
            clearTimeout(movIdTimer);
            movIdTimer = setTimeout(aplicarFiltroMovId, 250);
        });

        movIdInput.addEventListener("change", () => {
            clearTimeout(movIdTimer);
            aplicarFiltroMovId();
        });

        movIdInput.addEventListener("keydown", (e) => {
            if (e.key === "Enter") {
                e.preventDefault();
                clearTimeout(movIdTimer);
                aplicarFiltroMovId();
            }
        });
    }

    document.getElementById("gerente_select")?.addEventListener("change", (e) => {
        state.gerente = e.target.value;
        actualizarDashboard();
    });

    document.getElementById("marca_select")?.addEventListener("change", (e) => {
        state.marca = e.target.value;
        actualizarDashboard();
    });

    document.getElementById("articulo_select")?.addEventListener("change", (e) => {
        state.articulo = e.target.value;
        actualizarDashboard();
    });

    document.getElementById("year-selector")?.addEventListener("click", (e) => {
        const btn = e.target.closest(".seg-btn[data-year]");
        if (!btn) return;

        document
            .querySelectorAll("#year-selector .seg-btn")
            .forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");

        const nuevoAnio = btn.dataset.year || "ALL";
        if (state.year !== nuevoAnio) {
            state.year = nuevoAnio;
            // Al cambiar de año, reseteamos mes a "ALL" para evitar quedarnos con un mes inexistente
            state.month = "ALL";
            actualizarDashboard();
        }
    });

    document.getElementById("month-selector")?.addEventListener("click", (e) => {
        const btn = e.target.closest(".seg-btn[data-month]");
        if (!btn) return;

        document
            .querySelectorAll("#month-selector .seg-btn")
            .forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");

        const nuevoMes = btn.dataset.month || "ALL";
        if (state.month !== nuevoMes) {
            state.month = nuevoMes;
            actualizarDashboard();
        }
    });
}

// Arranque inicial cuando el DOM está listo
document.addEventListener("DOMContentLoaded", () => {
    bindControls();
    actualizarDashboard();
});

document.getElementById("btn_limpiar_filtros")?.addEventListener("click", () => {
        limpiarFiltros();
    });

document.getElementById("btn_descargar_excel")?.addEventListener("click", (event) => {
    event.stopPropagation();

    const params = new URLSearchParams();

    const sucursalesVal =
        Array.isArray(state.sucursales) && state.sucursales.length
            ? state.sucursales.join(",")
            : (state.sucursal || "");

    if (sucursalesVal) params.set("sucursal", sucursalesVal);
    if (state.gerente) params.set("gerente_regional", state.gerente);
    if (state.canal && state.canal !== "ALL") params.set("canal_agente", state.canal);
    if (state.clasificacion && state.clasificacion !== "ALL") {
        params.set("clasificacion", state.clasificacion);
    }
    if (state.movId) params.set("mov_id", state.movId);
    if (state.marca) params.set("marca", state.marca);
    if (state.linea && state.linea !== "ALL") params.set("linea", state.linea);
    if (state.articulo && state.articulo !== "ALL") params.set("articulo", state.articulo);
    if (state.year && state.year !== "ALL") params.set("year", state.year);
    if (state.month && state.month !== "ALL") params.set("month", state.month);
    if (state.busqueda) params.set("busqueda", state.busqueda);

    const queryString = params.toString();
    const url = queryString
        ? `/api/backorder/exportar?${queryString}`
        : "/api/backorder/exportar";

    window.location.href = url;
});

    