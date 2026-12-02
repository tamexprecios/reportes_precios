import threading
import time
import pandas as pd
import numpy as np
from io import BytesIO

from .sql_loader import cargar_datos_sql
from .excel_loader import cargar_excel_odbc
from app.excel_loader import asignar_gerente_por_sucursal


class BackOrderCache:
    def __init__(self, ttl_seconds: int = 300):
        self.ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._df: pd.DataFrame | None = None
        self._loaded_at: float = 0.0

    def get_df(self, loader_fn, force_refresh: bool = False) -> pd.DataFrame:
        now = time.time()
        is_expired = (self._df is None) or ((now - self._loaded_at) >= self.ttl_seconds)

        if force_refresh or is_expired:
            with self._lock:
                now = time.time()
                is_expired = (self._df is None) or ((now - self._loaded_at) >= self.ttl_seconds)
                if force_refresh or is_expired:
                    self._df = loader_fn()
                    self._loaded_at = time.time()

        return self._df

    def invalidate(self) -> None:
        with self._lock:
            self._df = None
            self._loaded_at = 0.0


# Instancia global del caché (5 minutos = 300 segundos)
cache_backorder = BackOrderCache(ttl_seconds=300)


def _cruzar_cable_no_cable(df_sql: pd.DataFrame, df_cable: pd.DataFrame) -> pd.DataFrame:
    """Cruza SQL con 'CABLE NO CABLE BACKORDER' por Articulo y clasifica en 'Cable' / 'No Cable'."""
    if df_sql.empty:
        return df_sql

    df = df_sql.copy()
    df["Articulo"] = df["Articulo"].fillna("").astype(str).str.strip().str.upper()

    if df_cable is None or df_cable.empty or "Articulo" not in df_cable.columns:
        df["ClasificacionArticulo"] = "No Cable"
        return df

    df_der = df_cable.copy()
    df_der["Articulo"] = df_der["Articulo"].fillna("").astype(str).str.strip().str.upper()
    df_der["_en_cable"] = True

    df = pd.merge(df, df_der.drop_duplicates(subset=["Articulo"]), on="Articulo", how="left")
    df["ClasificacionArticulo"] = df["_en_cable"].notna().map({True: "Cable", False: "No Cable"})
    df.drop(columns=["_en_cable"], inplace=True)

    return df

def _cruzar_agentes_y_canal(
    df_base: pd.DataFrame,
    df_agentes: pd.DataFrame,
    df_mostrador: pd.DataFrame,
) -> pd.DataFrame:
    """
    1. Relaciona 'AGENTES MOSTRADOR JUNIO 2026' con 'AGENTES ACT' para asignar 'MOSTRADOR' / 'MAYOREO'.
    2. Cruza el resultado con el DataFrame de SQL por 'Agente' para aportar 'NombreSucursal' y 'CanalAgente'.
    """
    if df_base.empty:
        return df_base

    df = df_base.copy()
    if "Agente" in df.columns:
        df["Agente"] = df["Agente"].fillna("").astype(str).str.strip().str.upper()
    else:
        df["NombreSucursal"] = "Sin Sucursal"
        df["CanalAgente"] = "MAYOREO"
        return df

    if df_agentes is None or df_agentes.empty or "Agente" not in df_agentes.columns:
        df["NombreSucursal"] = "Sin Sucursal"
        df["CanalAgente"] = "MAYOREO"
        return df

    # Paso 1: Enriquecer 'AGENTES ACT' con 'AGENTES MOSTRADOR JUNIO 2026'
    catalogo_agentes = df_agentes.copy()
    catalogo_agentes["Agente"] = catalogo_agentes["Agente"].fillna("").astype(str).str.strip().str.upper()
    catalogo_agentes = catalogo_agentes.drop_duplicates(subset=["Agente"])

    if df_mostrador is not None and not df_mostrador.empty and "Agente" in df_mostrador.columns:
        mostrador_clean = df_mostrador.copy()
        mostrador_clean["Agente"] = mostrador_clean["Agente"].fillna("").astype(str).str.strip().str.upper()
        mostrador_clean["_es_mostrador"] = True
        mostrador_clean = mostrador_clean[["Agente", "_es_mostrador"]].drop_duplicates(subset=["Agente"])

        catalogo_agentes = pd.merge(catalogo_agentes, mostrador_clean, on="Agente", how="left")
        catalogo_agentes["CanalAgente"] = catalogo_agentes["_es_mostrador"].notna().map(
            {True: "MOSTRADOR", False: "MAYOREO"}
        )
        catalogo_agentes.drop(columns=["_es_mostrador"], inplace=True)
    else:
        catalogo_agentes["CanalAgente"] = "MAYOREO"

    cols_catalogo = ["Agente", "CanalAgente"]
    if "NombreSucursal" in catalogo_agentes.columns:
        cols_catalogo.append("NombreSucursal")

    if "GerenteRegional" in catalogo_agentes.columns:
        cols_catalogo.append("GerenteRegional")

    # Paso 2: Cruzar SQL con el catálogo ya resuelto de Agentes
    df = pd.merge(df, catalogo_agentes[cols_catalogo], on="Agente", how="left")

    if "NombreSucursal" in df.columns:
        df["NombreSucursal"] = df["NombreSucursal"].fillna("Sin Sucursal").astype(str).str.strip()
        df.loc[df["NombreSucursal"] == "", "NombreSucursal"] = "Sin Sucursal"
    else:
        df["NombreSucursal"] = "Sin Sucursal"

    df["CanalAgente"] = df["CanalAgente"].fillna("MAYOREO").astype(str).str.strip().str.upper()
    df.loc[df["CanalAgente"] == "", "CanalAgente"] = "MAYOREO"

    if "GerenteRegional" in df.columns:
        df["GerenteRegional"] = df["GerenteRegional"].fillna("").astype(str).str.strip()
    else:
        df["GerenteRegional"] = ""

    return df

def _formatear_obs_valor(val):
    if pd.isna(val):
        return ""
    s = str(val).strip()
    if not s or s.lower() in {"nan", "none", "null"}:
        return ""
    try:
        num = float(s.replace(",", ""))
        if num == 0:
            return "0"
        if num.is_integer():
            return str(int(num))
        return str(num)
    except ValueError:
        return s


def _cruzar_anticipos(df_base: pd.DataFrame, df_anticipos: pd.DataFrame) -> pd.DataFrame:
    """Cruza por folio de pedido (MovID), asigna 'Anticipo Crédito' y 'Observaciones' y calcula '% Anticipo'."""
    if df_base.empty:
        return df_base

    df = df_base.copy()
    col_destino = "Anticipo Crédito"
    col_origen = "Anticipo credito sin IVA"
    col_pct = "% Anticipo"
    col_importe = "ImpNeto"
    col_obs = "Observaciones"
    col_obs_origen = "Anticipo Cliente"

    if col_destino in df.columns:
        df = df.drop(columns=[col_destino])
    if col_obs in df.columns:
        df = df.drop(columns=[col_obs])

    print("DEBUG anticipos empty:", df_anticipos is None or df_anticipos.empty)
    if df_anticipos is not None and not df_anticipos.empty:
        print("DEBUG anticipos cols:", list(df_anticipos.columns))
        print("DEBUG SQL MovID:", df["MovID"].dropna().astype(str).unique()[:5])
        print(
            "DEBUG Excel MovID PEDIDO:",
            df_anticipos["MovID PEDIDO"].dropna().astype(str).unique()[:5]
            if "MovID PEDIDO" in df_anticipos.columns
            else "NO COL",
        )
        print(
            "DEBUG valores Anticipo Cliente:",
            df_anticipos["Anticipo Cliente"].dropna().astype(str).unique()[:15]
            if "Anticipo Cliente" in df_anticipos.columns
            else "NO COL",
        )

    if (
        df_anticipos is None
        or df_anticipos.empty
        or "MovID PEDIDO" not in df_anticipos.columns
        or col_origen not in df_anticipos.columns
    ):
        df[col_destino] = 0.0
        df[col_pct] = 0.0
        df[col_obs] = ""
        return df

    df["_movid_key"] = df["MovID"].fillna("").astype(str).str.strip().str.upper()

    ant_limpio = df_anticipos.copy()
    ant_limpio["_movid_key"] = ant_limpio["MovID PEDIDO"].fillna("").astype(str).str.strip().str.upper()
    ant_limpio[col_origen] = pd.to_numeric(ant_limpio[col_origen], errors="coerce").fillna(0.0)

    ant_agrupado = (
        ant_limpio[ant_limpio["_movid_key"] != ""]
        .groupby("_movid_key", as_index=False)[col_origen]
        .sum()
        .rename(columns={col_origen: col_destino})
    )

    print("DEBUG anticipos rows:", len(df_anticipos))
    print("DEBUG sample MovID SQL:", df["_movid_key"].dropna().unique()[:5])
    print("DEBUG sample MovID PEDIDO:", ant_limpio["_movid_key"].dropna().unique()[:5])

    df = pd.merge(df, ant_agrupado, on="_movid_key", how="left")
    df[col_destino] = pd.to_numeric(df[col_destino], errors="coerce").fillna(0.0)

    es_primera_fila_pedido = (~df["_movid_key"].duplicated(keep="first")) & (df["_movid_key"] != "")
    df[col_destino] = np.where(es_primera_fila_pedido, df[col_destino], 0.0)

    if col_obs_origen in df_anticipos.columns:
        obs_limpio = df_anticipos.copy()
        obs_limpio["_movid_key"] = (
            obs_limpio["MovID PEDIDO"].fillna("").astype(str).str.strip().str.upper()
        )
        obs_limpio[col_obs_origen] = obs_limpio[col_obs_origen].apply(_formatear_obs_valor)

        folio_prueba = "2954331"
        print(
            "DEBUG folio en df_anticipos:",
            df_anticipos[
                df_anticipos["MovID PEDIDO"].astype(str).str.strip().str.upper() == folio_prueba
            ][["MovID PEDIDO", "Anticipo Cliente"]],
        )

        obs_limpio = obs_limpio[
            (obs_limpio["_movid_key"] != "") & (obs_limpio[col_obs_origen] != "")
        ]

        print(
            "DEBUG obs_limpio 3302415:",
            obs_limpio[obs_limpio["_movid_key"] == "3302415"][["_movid_key", col_obs_origen]],
        )

        obs_agrupado = (
            obs_limpio.groupby("_movid_key", as_index=False)[col_obs_origen]
            .agg(lambda s: " | ".join(dict.fromkeys(x for x in s if x)))
            .rename(columns={col_obs_origen: col_obs})
        )

        df = pd.merge(df, obs_agrupado, on="_movid_key", how="left")
        df[col_obs] = df[col_obs].fillna("").astype(str).str.strip()
        df[col_obs] = np.where(es_primera_fila_pedido, df[col_obs], "")
        
    else:
        df[col_obs] = ""

    if col_importe in df.columns:
        imp_num = pd.to_numeric(df[col_importe], errors="coerce").fillna(0.0)
        df[col_pct] = np.where(imp_num != 0, df[col_destino] / imp_num, 0.0)
    else:
        df[col_pct] = 0.0

    return df

def asignar_gerente_por_sucursal(
    df_unificado: pd.DataFrame,
    df_agentes: pd.DataFrame | None,
) -> pd.DataFrame:
    """Asigna GerenteRegional a cada fila según NombreSucursal usando el catálogo de agentes."""
    if df_unificado is None or df_unificado.empty:
        return df_unificado

    df = df_unificado.copy()

    if "NombreSucursal" not in df.columns:
        df["GerenteRegional"] = ""
        return df

    df["NombreSucursal"] = df["NombreSucursal"].fillna("").astype(str).str.strip()

    if df_agentes is None or df_agentes.empty:
        if "GerenteRegional" not in df.columns:
            df["GerenteRegional"] = ""
        return df

    ag = df_agentes.copy()
    if "NombreSucursal" not in ag.columns or "GerenteRegional" not in ag.columns:
        if "GerenteRegional" not in df.columns:
            df["GerenteRegional"] = ""
        return df

    ag["NombreSucursal"] = ag["NombreSucursal"].fillna("").astype(str).str.strip()
    ag["GerenteRegional"] = ag["GerenteRegional"].fillna("").astype(str).str.strip()

    ag_valid = ag[(ag["NombreSucursal"] != "") & (ag["GerenteRegional"] != "")]
    mapa_sucursal_gerente = (
        ag_valid.drop_duplicates(subset=["NombreSucursal"])
        .set_index("NombreSucursal")["GerenteRegional"]
        .to_dict()
    )

    # Normalización en mayúsculas para evitar diferencias de capitalización
    mapa_norm = {k.upper(): v for k, v in mapa_sucursal_gerente.items()}
    gerente_mapeado = df["NombreSucursal"].str.upper().map(mapa_norm).fillna("")

    if "GerenteRegional" in df.columns:
        actual = df["GerenteRegional"].fillna("").astype(str).str.strip()
        df["GerenteRegional"] = gerente_mapeado.where(gerente_mapeado != "", actual)
    else:
        df["GerenteRegional"] = gerente_mapeado

    return df

def _cargar_y_unificar_datos() -> pd.DataFrame:
    """Carga SQL y Excel, aplica los cruces paso a paso y devuelve un DataFrame unificado."""
    df_sql = cargar_datos_sql()
    archivos_excel = cargar_excel_odbc()

    df_unificado = _cruzar_cable_no_cable(df_sql, archivos_excel.get("cable_no_cable"))
    df_unificado = _cruzar_agentes_y_canal(
        df_unificado,
        archivos_excel.get("agentes"),
        archivos_excel.get("agentes_mostrador"),
    )
    df_unificado = asignar_gerente_por_sucursal(df_unificado, archivos_excel.get("agentes"))

    df_unificado = _cruzar_anticipos(df_unificado, archivos_excel.get("anticipos"))
    return df_unificado

def obtener_back_order_unificado(force_refresh: bool = False) -> pd.DataFrame:
    """Devuelve el DataFrame unificado desde caché (TTL 5 min) o fuerza su recarga."""
    return cache_backorder.get_df(_cargar_y_unificar_datos, force_refresh=force_refresh)

def aplicar_filtros_backorder(
    df_origen: pd.DataFrame,
    sucursal: str = "",
    gerente_regional: str = "",
    canal_agente: str = "",
    clasificacion: str = "",
    mov_id: str = "",
    marca: str = "",
    linea: str = "",
    articulo: str = "",
    year: str = "ALL",
    month: str = "ALL",
    busqueda: str = "",
) -> pd.DataFrame:
    """Aplica los filtros activos del dashboard a cualquier DataFrame de backorder."""
    if df_origen is None or df_origen.empty:
        return df_origen.copy() if isinstance(df_origen, pd.DataFrame) else pd.DataFrame()

    df = df_origen.copy()
    col_marca = (
        "Categoria_x"
        if "Categoria_x" in df.columns
        else ("Categoria_y" if "Categoria_y" in df.columns else ("Categoria" if "Categoria" in df.columns else None))
    )

    if sucursal and str(sucursal).strip().upper() not in ("", "ALL", "TODAS") and "NombreSucursal" in df.columns:
        sucursales_lista = [s.strip().upper() for s in str(sucursal).split(",") if s.strip()]
        if sucursales_lista:
            df = df[
                df["NombreSucursal"]
                .fillna("")
                .astype(str)
                .str.strip()
                .str.upper()
                .isin(sucursales_lista)
            ]

    if gerente_regional and str(gerente_regional).strip().upper() not in ("", "ALL", "TODOS") and "GerenteRegional" in df.columns:
        df = df[
            df["GerenteRegional"].fillna("").astype(str).str.strip().str.upper()
            == str(gerente_regional).strip().upper()
        ]

    if marca and str(marca).strip().upper() not in ("", "ALL", "TODAS") and col_marca and col_marca in df.columns:
        df = df[
            df[col_marca].fillna("").astype(str).str.strip().str.upper()
            == str(marca).strip().upper()
        ]

    if canal_agente and str(canal_agente).strip().upper() not in ("", "ALL", "TODOS") and "CanalAgente" in df.columns:
        df = df[
            df["CanalAgente"].fillna("").astype(str).str.strip().str.upper()
            == str(canal_agente).strip().upper()
        ]

    if clasificacion and str(clasificacion).strip().upper() not in ("", "ALL", "TODOS") and "ClasificacionArticulo" in df.columns:
        df = df[
            df["ClasificacionArticulo"].fillna("").astype(str).str.strip()
            == str(clasificacion).strip()
        ]

    if mov_id and "MovID" in df.columns:
        df = df[
            df["MovID"].fillna("").astype(str).str.upper().str.contains(mov_id.strip().upper(), regex=False)
        ]

    if linea and str(linea).strip().upper() not in ("", "ALL", "TODAS") and "Linea" in df.columns:
        df = df[df["Linea"].fillna("").astype(str).str.strip() == str(linea).strip()]

    if articulo and str(articulo).strip().upper() not in ("", "ALL", "TODOS") and "ClasificacionArticulo" in df.columns:
        df = df[
            df["ClasificacionArticulo"].fillna("").astype(str).str.strip().str.upper()
            == str(articulo).strip().upper()
        ]

    if "FechaEmision" in df.columns and ((year and str(year).upper() != "ALL") or (month and str(month).upper() != "ALL")):
        fechas = pd.to_datetime(df["FechaEmision"], errors="coerce")
        if year and str(year).upper() != "ALL":
            df = df[fechas.dt.year == int(year)]
            fechas = pd.to_datetime(df["FechaEmision"], errors="coerce")
        if month and str(month).upper() != "ALL":
            df = df[fechas.dt.month == int(month)]

    if busqueda:
        termino = busqueda.strip().upper()
        cols_texto = [
            c
            for c in [
                "Mov",
                "MovID",
                "Cliente",
                "NombreCliente",
                "Agente",
                "Articulo",
                "Linea",
                "Linea_x",
                "Categoria",
                "Categoria_x",
            ]
            if c in df.columns
        ]
        if cols_texto:
            mascara = pd.Series(False, index=df.index)
            for col in cols_texto:
                mascara = mascara | df[col].fillna("").astype(str).str.upper().str.contains(termino, regex=False)
            df = df[mascara]

    return df

def filtrar_y_resumir_backorder(
    sucursal: str = "",
    gerente_regional: str = "",
    canal_agente: str = "",
    clasificacion: str = "",
    mov_id: str = "",
    marca: str = "",
    linea: str = "",
    articulo: str = "",
    year: str = "ALL",
    month: str = "ALL",
    busqueda: str = "",
    limite: int = 2000,
    force_refresh: bool = False,
) -> dict:
    """Filtra el DataFrame cacheado con los campos reales de SQL y devuelve KPIs, opciones y filas."""
    df_base = obtener_back_order_unificado(force_refresh=force_refresh).copy()

    if df_base.empty:
        return {
            "kpis": {
                "total_partidas": 0,
                "total_unidades": 0.0,
                "total_importe": 0.0,
                "total_pedidos": 0,
                "mostrador": 0,
                "mayoreo": 0,
            },
            "opciones": {
                "sucursales": [],
                "gerentes": [],
                "marcas": [],
                "lineas": [],
                "articulos": [],
                "mov_ids": [],
                "anios": [],
            },
            "total_filtrado": 0,
            "mostrando": 0,
            "filas": [],
        }

    df_sucursales = df_base
    if gerente_regional and str(gerente_regional).strip().upper() not in ("", "ALL", "TODOS") and "GerenteRegional" in df_sucursales.columns:
        df_sucursales = df_sucursales[
            df_sucursales["GerenteRegional"].fillna("").astype(str).str.strip().str.upper()
            == str(gerente_regional).strip().upper()
        ]

    sucursales_opts = (
        sorted([
            s for s in df_sucursales["NombreSucursal"].dropna().astype(str).str.strip().unique()
            if s and s != "Sin Sucursal"
        ])
        if "NombreSucursal" in df_sucursales.columns
        else []
    )
    if "NombreSucursal" in df_sucursales.columns and (df_sucursales["NombreSucursal"] == "Sin Sucursal").any():
        sucursales_opts.append("Sin Sucursal")

    gerentes_opts = (
        sorted([
            g for g in df_base["GerenteRegional"].dropna().astype(str).str.strip().unique()
            if g and g.upper() not in ("SIN GERENTE", "NAN", "NONE")
        ])
        if "GerenteRegional" in df_base.columns
        else []
    )

    print("DEBUG cols df_base:", list(df_base.columns))
    print("DEBUG marca param:", repr(marca))
    if "Categoria" in df_base.columns:
        print("DEBUG Categoria sample:", df_base["Categoria"].dropna().astype(str).str.strip().unique()[:10])

    col_marca = "Categoria_x" if "Categoria_x" in df_base.columns else (
    "Categoria_y" if "Categoria_y" in df_base.columns else None
    )

    marcas_opts = (
        sorted([
            x for x in df_base[col_marca].dropna().astype(str).str.strip().unique()
            if x and x.upper() not in ("NAN", "NONE", "NULL")
        ])
        if col_marca
        else []
    )
    
    lineas_opts = (
        sorted([x for x in df_base["Linea"].dropna().astype(str).str.strip().unique() if x])
        if "Linea" in df_base.columns
        else []
    )

    articulos_opts = (
        [c for c in ["Cable", "No Cable"] if "ClasificacionArticulo" in df_base.columns and (df_base["ClasificacionArticulo"] == c).any()]
        if "ClasificacionArticulo" in df_base.columns
        else ["Cable", "No Cable"]
    )
    
    mov_ids_opts = (
        sorted([x for x in df_base["MovID"].dropna().astype(str).str.strip().unique() if x])[:1000]
        if "MovID" in df_base.columns
        else []
    )
  
    df = aplicar_filtros_backorder(
        df_base,
        sucursal=sucursal,
        gerente_regional=gerente_regional,
        canal_agente=canal_agente,
        clasificacion=clasificacion,
        mov_id=mov_id,
        marca=marca,
        linea=linea,
        articulo=articulo,
        year=year,
        month=month,
        busqueda=busqueda,
    )

    from .base_backorder import calcular_reduccion_backorder, obtener_base_backorder

    df_base_10nov = obtener_base_backorder()
    df_base_10nov_filtrado = aplicar_filtros_backorder(
        df_base_10nov,
        sucursal=sucursal,
        gerente_regional=gerente_regional,
        canal_agente=canal_agente,
        clasificacion=clasificacion,
        mov_id=mov_id,
        marca=marca,
        linea=linea,
        articulo=articulo,
        year=year,
        month=month,
        busqueda=busqueda,
    )
    reduccion_backorder = calcular_reduccion_backorder(df, df_base_10nov_filtrado)
    
    anios_opts = []
    meses_por_anio = {}
    meses_opts = []

    if "FechaEmision" in df.columns and not df.empty:
        fechas_dt = pd.to_datetime(df["FechaEmision"], errors="coerce").dropna()
        if not fechas_dt.empty:
            df_fechas = pd.DataFrame({
                "anio": fechas_dt.dt.year.astype(int),
                "mes": fechas_dt.dt.month.astype(int),
            })
            anios_opts = sorted(df_fechas["anio"].unique().tolist())

            for a, grp in df_fechas.groupby("anio"):
                meses_por_anio[int(a)] = sorted(grp["mes"].unique().tolist())

            if year and str(year).upper() != "ALL":
                try:
                    anio_sel = int(year)
                    meses_opts = meses_por_anio.get(anio_sel, [])
                except ValueError:
                    meses_opts = sorted(df_fechas["mes"].unique().tolist())
            else:
                meses_opts = sorted(df_fechas["mes"].unique().tolist())

    col_cantidad = "CantidadPendiente" if "CantidadPendiente" in df.columns else ("Cantidad" if "Cantidad" in df.columns else None)
    col_importe = "ImpNeto" if "ImpNeto" in df.columns else ("ImpBruto" if "ImpBruto" in df.columns else None)

    total_unidades = float(pd.to_numeric(df[col_cantidad], errors="coerce").fillna(0).sum()) if col_cantidad else 0.0
    total_importe = float(pd.to_numeric(df[col_importe], errors="coerce").fillna(0).sum()) if col_importe else 0.0
    total_pedidos = int(df["MovID"].nunique()) if "MovID" in df.columns else int(len(df))
    conteo_canal = df["CanalAgente"].value_counts().to_dict() if "CanalAgente" in df.columns else {}

    gerente_regional = ""
    if "GerenteRegional" in df.columns and not df.empty:
        vals_ger = [
            str(x).strip()
            for x in df["GerenteRegional"].dropna()
            if str(x).strip() and str(x).strip().upper() not in ("SIN GERENTE", "NAN", "NONE")
        ]
        if vals_ger:
            gerente_regional = vals_ger[0]

    promedio_dias_bo = 0.0
    if "FechaEmision" in df.columns and not df.empty:
        fechas_bo = pd.to_datetime(df["FechaEmision"], errors="coerce")
        dias_bo = (pd.Timestamp.now().normalize() - fechas_bo.dt.normalize()).dt.days.dropna()
        if not dias_bo.empty:
            promedio_dias_bo = round(float(dias_bo.mean()), 1)

    kpis = {
        "total_partidas": int(len(df)),
        "total_unidades": round(total_unidades, 2),
        "total_importe": round(total_importe, 2),
        "total_pedidos": total_pedidos,
        "mostrador": int(conteo_canal.get("MOSTRADOR", 0)),
        "mayoreo": int(conteo_canal.get("MAYOREO", 0)),
        "gerente_regional": gerente_regional,
        "promedio_dias_bo": promedio_dias_bo,
    }

    if "FechaEmision" in df.columns:
        fechas_emision = pd.to_datetime(df["FechaEmision"], errors="coerce")
        dias_calc = (pd.Timestamp.now().normalize() - fechas_emision.dt.normalize()).dt.days
        df["DiasTranscurridos"] = dias_calc.fillna(0).clip(lower=0).astype(int)
    else:
        df["DiasTranscurridos"] = 0

    def _estatus_bo(dias: int) -> str:
        if dias <= 90:
            return "Revisar"
        if dias <= 150:
            return "Revisar anticipo"
        return "Revisión urgente"

    df["EstatusBO"] = df["DiasTranscurridos"].apply(_estatus_bo)

    cols_tabla = [
        c for c in [
            "Mov",
            "MovID",
            "Cliente",
            "NombreCliente",
            "FechaEmision",
            "FechaRequerida",
            "Almacen",
            "Articulo",
            "Linea_x",
            "Categoria_x",
            "ClasificacionArticulo",
            "ABCGral",
            "ABCSuc",
            "Agente",
            "NombreSucursal",
            "CanalAgente",
            "CantidadPendiente",
            "Cantidad",
            "Precio",
            "ImpBruto",
            "Descuento",
            "ImpNeto",
            "Anticipo Crédito",
            "% Anticipo",
            "Observaciones",
            "Moneda",
            "DiasTranscurridos",
            "EstatusBO",
        ]
        if c in df.columns
    ]

    if col_importe and col_importe in df.columns and not df.empty:
        df["_orden_importe"] = pd.to_numeric(df[col_importe], errors="coerce").fillna(0.0)
        df = df.sort_values(by="_orden_importe", ascending=False, kind="mergesort").drop(columns=["_orden_importe"])

    df_vista = df[cols_tabla].head(limite).copy()
    if "FechaEmision" in df_vista.columns:
        df_vista["FechaEmision"] = (
            pd.to_datetime(df_vista["FechaEmision"], errors="coerce").dt.strftime("%d-%m-%Y").fillna("")
        )


    df_vista = df_vista.rename(columns={
        "Linea_x": "Linea",
        "Categoria_x": "Marca",
    })

    if "% Anticipo" in df_vista.columns:
        pct_num = pd.to_numeric(df_vista["% Anticipo"], errors="coerce").fillna(0.0)
        print("DEBUG df_vista % Anticipo > 0:", int((pct_num > 0).sum()))
        print(
            df_vista.loc[pct_num > 0, ["MovID", "ImpNeto", "Anticipo Crédito", "% Anticipo"]].head(5)
        )
    else:
        print("DEBUG: '% Anticipo' NO está en df_vista.columns:", list(df_vista.columns))

    columnas_salida = list(df_vista.columns)
    filas = df_vista.fillna("").to_dict(orient="records")

    return {
        "kpis": kpis,
        "opciones": {
            "sucursales": sucursales_opts,
            "gerentes": gerentes_opts,
            "marcas": marcas_opts,
            "lineas": lineas_opts,
            "articulos": articulos_opts,
            "mov_ids": mov_ids_opts,
            "anios": anios_opts,
            "meses": meses_opts,
            "meses_por_anio": meses_por_anio
        },
        "total_filtrado": int(len(df)),
        "mostrando": int(len(filas)),
        "columnas": columnas_salida,
        "filas": filas,
    }

def _primer_valor_limpio(serie: pd.Series) -> str:
    for v in serie.dropna():
        texto = str(v).strip()
        if texto and texto.upper() not in ("NAN", "NONE", "NULL"):
            return texto
    return ""


def _clasificacion_articulo_pedido(serie: pd.Series) -> str:
    valores = [
        str(v).strip()
        for v in serie.dropna()
        if str(v).strip() and str(v).strip().upper() not in ("NAN", "NONE", "NULL")
    ]
    if not valores:
        return ""
    unicos = list(dict.fromkeys(valores))
    return unicos[0] if len(unicos) == 1 else ", ".join(unicos)


def construir_excel_backorder_por_pedido(filtros: dict) -> BytesIO:
    resultado = filtrar_y_resumir_backorder(
        sucursal=filtros.get("sucursal", ""),
        gerente_regional=filtros.get("gerente_regional", ""),
        canal_agente=filtros.get("canal_agente", "ALL"),
        clasificacion=filtros.get("clasificacion", "ALL"),
        mov_id=filtros.get("mov_id", ""),
        marca=filtros.get("marca", ""),
        linea=filtros.get("linea", "ALL"),
        articulo=filtros.get("articulo", "ALL"),
        year=filtros.get("year", "ALL"),
        month=filtros.get("month", "ALL"),
        busqueda=filtros.get("busqueda", ""),
        limite=1_000_000,
        force_refresh=False,
    )

    columnas_12 = [
        "MovID",
        "Fecha Emision",
        "Cliente",
        "NombreCliente",
        "Cantidad",
        "ImporteTotal",
        "Anticipo",
        "Sucursal Agente",
        "Gerente Regional",
        "Dias Back Order",
        "Estatus Back Order",
        "Artículo",
    ]

    filas = resultado.get("filas", [])
    if not filas:
        df_out = pd.DataFrame(columns=columnas_12)
    else:
        df_raw = pd.DataFrame(filas)
        df_raw["MovID"] = (
            df_raw["MovID"].fillna("").astype(str).str.strip()
            if "MovID" in df_raw.columns
            else ""
        )

        df_base_ref = obtener_back_order_unificado()
        mapa_mov_gerente = {}
        if df_base_ref is not None and not df_base_ref.empty and "MovID" in df_base_ref.columns:
            ref_copy = df_base_ref.copy()
            ref_copy["MovID"] = ref_copy["MovID"].fillna("").astype(str).str.strip()
            if "GerenteRegional" in ref_copy.columns:
                ref_ger = ref_copy[ref_copy["GerenteRegional"].fillna("").astype(str).str.strip() != ""]
                mapa_mov_gerente = (
                    ref_ger.drop_duplicates(subset=["MovID"])
                    .set_index("MovID")["GerenteRegional"]
                    .astype(str)
                    .str.strip()
                    .to_dict()
                )

        df_raw["_cant_num"] = pd.to_numeric(
            df_raw.get("CantidadPendiente", df_raw.get("Cantidad", 0)),
            errors="coerce",
        ).fillna(0.0)

        df_raw["_imp_num"] = pd.to_numeric(
            df_raw.get("ImpNeto", df_raw.get("ImpBruto", 0)),
            errors="coerce",
        ).fillna(0.0)

        col_ant = "Anticipo Crédito" if "Anticipo Crédito" in df_raw.columns else "Anticipo_Credito"
        df_raw["_ant_num"] = pd.to_numeric(
            df_raw.get(col_ant, 0),
            errors="coerce",
        ).fillna(0.0)

        df_raw["_dias_num"] = pd.to_numeric(
            df_raw.get("DiasTranscurridos", 0),
            errors="coerce",
        ).fillna(0).clip(lower=0).astype(int)

        df_agentes_ref = cargar_excel_odbc().get("agentes")

        registros = []
        for mov_id, grp in df_raw.groupby("MovID", sort=False):
            gerente_reg = ""
            for col_ger in ("GerenteRegional", "Gerente_Regional", "Gerente Regional"):
                if col_ger in grp.columns:
                    val_ger = _primer_valor_limpio(grp[col_ger])
                    if val_ger:
                        gerente_reg = val_ger
                        break               

            registros = []
        for mov_id, grp in df_raw.groupby("MovID", sort=False):
            sucursal_ag = (
                _primer_valor_limpio(grp["NombreSucursal"])
                if "NombreSucursal" in grp.columns
                else ""
            )

            gerente_reg = ""
            for col_ger in ("GerenteRegional", "Gerente_Regional", "Gerente Regional"):
                if col_ger in grp.columns:
                    val_ger = _primer_valor_limpio(grp[col_ger])
                    if val_ger:
                        gerente_reg = val_ger
                        break

            if not gerente_reg and mov_id in mapa_mov_gerente:
                gerente_reg = mapa_mov_gerente[mov_id]

            if not gerente_reg and sucursal_ag:
                tmp_df = pd.DataFrame({"NombreSucursal": [sucursal_ag]})
                tmp_df = asignar_gerente_por_sucursal(tmp_df, df_agentes_ref)
                gerente_reg = _primer_valor_limpio(tmp_df["GerenteRegional"])

            registros.append({
                "MovID": mov_id,
                "Fecha Emision": _primer_valor_limpio(grp["FechaEmision"]) if "FechaEmision" in grp.columns else "",
                "Cliente": _primer_valor_limpio(grp["Cliente"]) if "Cliente" in grp.columns else "",
                "NombreCliente": _primer_valor_limpio(grp["NombreCliente"]) if "NombreCliente" in grp.columns else "",
                "Cantidad": round(float(grp["_cant_num"].sum()), 2),
                "ImporteTotal": round(float(grp["_imp_num"].sum()), 2),
                "Anticipo": round(float(grp["_ant_num"].sum()), 2),
                "Sucursal Agente": sucursal_ag,
                "Gerente Regional": gerente_reg,
                "Dias Back Order": int(grp["_dias_num"].max()),
                "Estatus Back Order": _primer_valor_limpio(grp["EstatusBO"]) if "EstatusBO" in grp.columns else "",
                "Artículo": (
                    _clasificacion_articulo_pedido(grp["ClasificacionArticulo"])
                    if "ClasificacionArticulo" in grp.columns
                    else ""
                ),
            })

        df_out = pd.DataFrame(registros, columns=columnas_12)

        if not df_out.empty:
            total_cantidad = round(
                pd.to_numeric(df_out["Cantidad"], errors="coerce").fillna(0.0).sum(),
                2,
            )
            total_importe = round(
                pd.to_numeric(df_out["ImporteTotal"], errors="coerce").fillna(0.0).sum(),
                2,
            )

            fila_total = {col: "" for col in columnas_12}
            fila_total["Cantidad"] = total_cantidad
            fila_total["ImporteTotal"] = total_importe

            df_out = pd.concat(
                [df_out, pd.DataFrame([fila_total], columns=columnas_12)],
                ignore_index=True,
            )

    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df_out.to_excel(writer, index=False, sheet_name="BackOrder_Pedidos")
    output.seek(0)
    return output