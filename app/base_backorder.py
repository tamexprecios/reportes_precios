import os
import tempfile
import pandas as pd

RUTA_EXCEL_BASE = r"\\192.168.11.1\Precios\Pendientes Fernando Tabachnik\BACK ORDER RESPALDO PYTHON.xlsx"
HOJA_BASE = "Hoja1"
RUTA_PARQUET_BASE = os.path.join("cache", "backorder_10nov.parquet")


def _guardar_parquet_seguro(df: pd.DataFrame, ruta_final: str) -> None:
    carpeta = os.path.dirname(ruta_final)
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)

    fd, ruta_temporal = tempfile.mkstemp(suffix=".tmp", dir=carpeta or ".")
    os.close(fd)

    try:
        df.to_parquet(ruta_temporal, index=False)
        os.replace(ruta_temporal, ruta_final)
    except Exception:
        if os.path.exists(ruta_temporal):
            os.remove(ruta_temporal)
        raise


def generar_parquet_base(
    ruta_excel: str = RUTA_EXCEL_BASE,
    hoja: str = HOJA_BASE,
    ruta_salida: str = RUTA_PARQUET_BASE,
) -> pd.DataFrame:
    from .data_service import (
        _cruzar_agentes_y_canal,
        _cruzar_cable_no_cable,
        asignar_gerente_por_sucursal,
    )
    from .excel_loader import cargar_excel_odbc

    df = pd.read_excel(ruta_excel, sheet_name=hoja)
    df.columns = [str(c).strip() for c in df.columns]

    if "MovID" in df.columns:
        df["MovID"] = df["MovID"].fillna("").astype(str).str.strip()

    if "Articulo" in df.columns:
        df["Articulo"] = df["Articulo"].fillna("").astype(str).str.strip()

    if "Almacen" in df.columns:
        df["Almacen"] = df["Almacen"].fillna("").astype(str).str.strip()

    if "Agente" in df.columns:
        df["Agente"] = df["Agente"].fillna("").astype(str).str.strip()

    for col in ["Cantidad", "CantidadPendiente", "ImpNeto", "ImpBruto", "Precio"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    archivos_excel = cargar_excel_odbc()
    df = _cruzar_cable_no_cable(df, archivos_excel.get("cable_no_cable"))
    df = _cruzar_agentes_y_canal(
        df,
        archivos_excel.get("agentes"),
        archivos_excel.get("agentes_mostrador"),
    )
    df = asignar_gerente_por_sucursal(df, archivos_excel.get("agentes"))

    _guardar_parquet_seguro(df, ruta_salida)
    return df

def _contar_pedidos_unicos(df: pd.DataFrame) -> int:
    if "MovID" not in df.columns or df.empty:
        return 0
    s = df["MovID"].fillna("").astype(str).str.strip()
    s = s[~s.isin(["", "NONE", "NAN", "NULL"])]
    return int(s.nunique())


def obtener_base_backorder(
    ruta_parquet: str = RUTA_PARQUET_BASE,
    recargar: bool = False,
) -> pd.DataFrame:
    global _CACHE_BASE_DF, _CACHE_BASE_RUTA

    if (
        not recargar
        and _CACHE_BASE_DF is not None
        and _CACHE_BASE_RUTA == ruta_parquet
    ):
        return _CACHE_BASE_DF

    df = pd.read_parquet(ruta_parquet)
    df.columns = [str(c).strip() for c in df.columns]

    if "MovID" in df.columns:
        df["MovID"] = df["MovID"].fillna("").astype(str).str.strip()

    for col in ["Cantidad", "ImpNeto"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    _CACHE_BASE_DF = df
    _CACHE_BASE_RUTA = ruta_parquet
    return _CACHE_BASE_DF


_CACHE_BASE_DF: pd.DataFrame | None = None
_CACHE_BASE_RUTA: str | None = None


def _contar_pedidos_unicos(df: pd.DataFrame) -> int:
    if df is None or df.empty or "MovID" not in df.columns:
        return 0
    s = df["MovID"].fillna("").astype(str).str.strip()
    s = s[~s.isin(["", "NONE", "NAN", "NULL"])]
    return int(s.nunique())


def obtener_base_backorder(
    ruta_parquet: str = RUTA_PARQUET_BASE,
    recargar: bool = False,
) -> pd.DataFrame:
    global _CACHE_BASE_DF, _CACHE_BASE_RUTA

    if (
        not recargar
        and _CACHE_BASE_DF is not None
        and _CACHE_BASE_RUTA == ruta_parquet
    ):
        return _CACHE_BASE_DF

    df = pd.read_parquet(ruta_parquet)
    df.columns = [str(c).strip() for c in df.columns]

    if "MovID" in df.columns:
        df["MovID"] = df["MovID"].fillna("").astype(str).str.strip()

    for col in ["Cantidad", "ImpNeto"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    _CACHE_BASE_DF = df
    _CACHE_BASE_RUTA = ruta_parquet
    return _CACHE_BASE_DF


def _obtener_set_pedidos(df: pd.DataFrame) -> set[str]:
    if df is None or df.empty or "MovID" not in df.columns:
        return set()
    s = df["MovID"].fillna("").astype(str).str.strip()
    s = s[~s.isin(["", "NONE", "NAN", "NULL"])]
    return set(s.unique())


def calcular_reduccion_backorder(
    df_actual_filtrado: pd.DataFrame,
    df_base_filtrado: pd.DataFrame,
) -> dict[str, float | int | str]:
    pedidos_base = _obtener_set_pedidos(df_base_filtrado)
    pedidos_actual = _obtener_set_pedidos(df_actual_filtrado)
    pedidos_eliminados = len(pedidos_base - pedidos_actual)

    base_importe = (
        float(pd.to_numeric(df_base_filtrado["ImpNeto"], errors="coerce").fillna(0.0).sum())
        if df_base_filtrado is not None and not df_base_filtrado.empty and "ImpNeto" in df_base_filtrado.columns
        else 0.0
    )
    actual_importe = (
        float(pd.to_numeric(df_actual_filtrado["ImpNeto"], errors="coerce").fillna(0.0).sum())
        if df_actual_filtrado is not None and not df_actual_filtrado.empty and "ImpNeto" in df_actual_filtrado.columns
        else 0.0
    )

    return {
        "fecha_referencia": "10 de noviembre",
        "pedidos_eliminados": int(pedidos_eliminados),
        "base_importe": round(base_importe, 2),
        "actual_importe": round(actual_importe, 2),
        "reduccion_importe": round(base_importe - actual_importe, 2),
    }

if __name__ == "__main__":
    df_base = generar_parquet_base()
    pedidos_unicos = (
        df_base["MovID"]
        .loc[~df_base["MovID"].isin(["", "NONE", "NAN", "NULL"])]
        .nunique()
        if "MovID" in df_base.columns
        else 0
    )
    cant_total = df_base["Cantidad"].sum() if "Cantidad" in df_base.columns else 0
    imp_total = df_base["ImpNeto"].sum() if "ImpNeto" in df_base.columns else 0

    print(f"Parquet generado en: {RUTA_PARQUET_BASE}")
    print(
        f"Filas: {len(df_base)} | Pedidos (MovID): {pedidos_unicos} | "
        f"Cantidad: {cant_total:,.2f} | ImpNeto: {imp_total:,.2f}"
    )