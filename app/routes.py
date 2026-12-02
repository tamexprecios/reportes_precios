from flask import Blueprint, jsonify, render_template, request, send_file
from .data_service import (
    construir_excel_backorder_por_pedido,
    filtrar_y_resumir_backorder,
    obtener_back_order_unificado,
)

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    df = obtener_back_order_unificado()

    sucursales = (
        sorted(df["NombreSucursal"].dropna().unique().tolist())
        if not df.empty and "NombreSucursal" in df.columns
        else []
    )
    canales = ["MOSTRADOR", "MAYOREO"]
    clasificaciones = ["Cable", "No Cable"]

    return render_template(
        "dashboard.html",
        sucursales=sucursales,
        canales=canales,
        clasificaciones=clasificaciones,
    )

@bp.route("/api/backorder")
def api_backorder():
    sucursal = request.args.get("sucursal", "ALL")
    gerente_regional = request.args.get("gerente_regional", "")
    canal_agente = request.args.get("canal_agente", "ALL")
    clasificacion = request.args.get("clasificacion", "ALL")
    mov_id = request.args.get("mov_id", "")
    marca = request.args.get("marca", "")
    articulo = request.args.get("articulo", "ALL")
    year = request.args.get("year", "ALL")
    month = request.args.get("month", "ALL")
    busqueda = request.args.get("busqueda", "")
    limite = request.args.get("limite", 200, type=int)
    force_refresh = request.args.get("refresh", "0") == "1"

    resultado = filtrar_y_resumir_backorder(
        sucursal=sucursal,
        gerente_regional=gerente_regional,
        canal_agente=canal_agente,
        clasificacion=clasificacion,
        mov_id=mov_id,
        marca=marca,
        articulo=articulo,
        year=year,
        month=month,
        busqueda=busqueda,
        limite=min(max(limite, 10), 1000),
        force_refresh=force_refresh,
    )
    return jsonify(resultado)

@bp.route("/api/backorder/exportar", methods=["GET"])
def api_backorder_exportar():
    filtros = {
        "sucursal": request.args.get("sucursal", ""),
        "gerente_regional": request.args.get("gerente_regional", ""),
        "canal_agente": request.args.get("canal_agente", "ALL"),
        "clasificacion": request.args.get("clasificacion", "ALL"),
        "mov_id": request.args.get("mov_id", ""),
        "marca": request.args.get("marca", ""),
        "linea": request.args.get("linea", "ALL"),
        "articulo": request.args.get("articulo", "ALL"),
        "year": request.args.get("year", "ALL"),
        "month": request.args.get("month", "ALL"),
        "busqueda": request.args.get("busqueda", ""),
    }
    excel_stream = construir_excel_backorder_por_pedido(filtros)
    return send_file(
        excel_stream,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name="back_order_pedidos.xlsx",
    )