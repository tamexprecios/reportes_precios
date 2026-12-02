import os
import pandas as pd
from dotenv import load_dotenv

load_dotenv()

RUTA_PRECIOS = os.getenv("RUTA_PRECIOS", r"\\192.168.11.1\Precios")
RUTA_AGENTES = os.getenv("RUTA_AGENTES", r"\\192.168.11.1\Precios\Pendientes Fernando Tabachnik")
RUTA_ANTICIPOS = os.getenv(
    "RUTA_ANTICIPOS",
    r"\\192.168.11.1\Precios\Pendientes Fernando Tabachnik\BACK ORDERS\ANTICIPOS CLIENTE  04-11-2026.xlsx",
)

def _leer_excel_si_existe(ruta_archivo: str) -> pd.DataFrame:
    """Lee un archivo Excel si existe; de lo contrario retorna un DataFrame vacío."""
    if not ruta_archivo or not os.path.exists(ruta_archivo):
        print(f"Aviso: no se encontró el archivo Excel en '{ruta_archivo}'.")
        return pd.DataFrame()
    return pd.read_excel(ruta_archivo)


def cargar_cable_no_cable() -> pd.DataFrame:
    """Carga el catálogo 'CABLE NO CABLE BACKORDER.xlsx' desde la carpeta de red."""
    archivo = os.path.join(RUTA_PRECIOS, "CABLE NO CABLE BACKORDER.xlsx")
    df = _leer_excel_si_existe(archivo)

    if not df.empty and "Articulo" in df.columns:
        df["Articulo"] = df["Articulo"].astype(str).str.strip()
        df["ClasificacionArticulo"] = "Cable"
        cols_utiles = [
            c for c in ["Articulo", "Prefijo", "Descripcion", "Familia", "Linea", "Categoria", "ClasificacionArticulo"]
            if c in df.columns
        ]
        df = df[cols_utiles].drop_duplicates(subset=["Articulo"])

    return df


def cargar_agentes_act() -> pd.DataFrame:
    """Carga la hoja 'Agentes' de 'AGENTES ACT.xlsx' y conserva NombreSucursal."""
    archivo = os.path.join(RUTA_AGENTES, "AGENTES ACT.xlsx")

    if not archivo or not os.path.exists(archivo):
        print(f"Aviso: no se encontró el archivo Excel en '{archivo}'.")
        return pd.DataFrame()

    try:
        df = pd.read_excel(archivo, sheet_name="Agentes")
    except Exception as e:
        print(f"Error al leer la hoja 'Agentes' en '{archivo}': {e}")
        return pd.DataFrame()

    if not df.empty and "Agente" in df.columns:
        df["Agente"] = df["Agente"].fillna("").astype(str).str.strip().str.upper()
        cols_utiles = [
            c for c in ["Agente", "Nombre", "Estatus", "SucursalEmpresa", "NombreSucursal", "GerenteRegional"]
            if c in df.columns
        ]
        df = df[cols_utiles].drop_duplicates(subset=["Agente"])

    return df

def asignar_gerente_por_sucursal(df_pedidos: pd.DataFrame, df_agentes: pd.DataFrame) -> pd.DataFrame:
    """Asigna 'GerenteRegional' en df_pedidos según la 'NombreSucursal' registrada en AGENTES ACT."""
    if df_pedidos.empty:
        return df_pedidos

    df = df_pedidos.copy()
    if "GerenteRegional" not in df.columns:
        df["GerenteRegional"] = ""

    if (
        df_agentes is None
        or df_agentes.empty
        or "NombreSucursal" not in df_agentes.columns
        or "GerenteRegional" not in df_agentes.columns
        or "NombreSucursal" not in df.columns
    ):
        return df

    mapa = (
        df_agentes[["NombreSucursal", "GerenteRegional"]]
        .assign(
            _suc=lambda d: d["NombreSucursal"].fillna("").astype(str).str.strip().str.upper(),
            _ger=lambda d: d["GerenteRegional"].fillna("").astype(str).str.strip(),
        )
    )
    mapa = mapa[(mapa["_suc"] != "") & (mapa["_ger"] != "")].drop_duplicates(subset=["_suc"])
    dic_gerente = dict(zip(mapa["_suc"], mapa["_ger"]))

    suc_pedido = df["NombreSucursal"].fillna("").astype(str).str.strip().str.upper()
    df["GerenteRegional"] = suc_pedido.map(dic_gerente).fillna(
        df["GerenteRegional"].fillna("").astype(str).str.strip()
    )
    return df

def cargar_agentes_mostrador() -> pd.DataFrame:
    """Carga la hoja 'AGENTES MOSTRADOR' de 'AGENTES MOSTRADOR JUNIO 2026.xlsx'."""
    archivo = os.path.join(RUTA_AGENTES, "AGENTES MOSTRADOR JUNIO 2026.xlsx")

    if not archivo or not os.path.exists(archivo):
        print(f"Aviso: no se encontró el archivo Excel en '{archivo}'.")
        return pd.DataFrame()

    try:
        df = pd.read_excel(archivo, sheet_name="AGENTES MOSTRADOR")
    except Exception as e:
        print(f"Error al leer la hoja 'AGENTES MOSTRADOR' en '{archivo}': {e}")
        return pd.DataFrame()

    if not df.empty:
        if "AGENTE" in df.columns and "Agente" not in df.columns:
            df = df.rename(columns={"AGENTE": "Agente"})

        if "Agente" in df.columns:
            df["Agente"] = df["Agente"].fillna("").astype(str).str.strip().str.upper()
            df["CanalAgente"] = "Mostrador"
            cols_utiles = [c for c in ["Agente", "SUCURSAL", "NOMBRE", "ESTATUS", "CanalAgente"] if c in df.columns]
            df = df[cols_utiles].drop_duplicates(subset=["Agente"])

    return df

def cargar_anticipos() -> pd.DataFrame:
    """Carga la hoja 'COORD.NORTE' del archivo de anticipos."""
    archivo = RUTA_ANTICIPOS

    if not archivo or not os.path.exists(archivo):
        print(f"Aviso: no se encontró el archivo Excel en '{archivo}'.")
        carpeta = os.path.dirname(archivo) if archivo else ""
        if carpeta and os.path.isdir(carpeta):
            print("Archivos en BACK ORDERS:", [repr(f) for f in os.listdir(carpeta)])
        else:
            print("No se puede listar la carpeta:", repr(carpeta))
        return pd.DataFrame()

    try:
        df = pd.read_excel(archivo, sheet_name="COORD. NORTE")
    except Exception as e:
        print(f"Error al leer la hoja 'COORD. NORTE' en '{archivo}': {e}")
        return pd.DataFrame()

    if not df.empty:
        df.columns = [str(c).strip() for c in df.columns]

        if "MovID PEDIDO" in df.columns:
            df["MovID PEDIDO"] = df["MovID PEDIDO"].fillna("").astype(str).str.strip().str.upper()

        if "Cliente" in df.columns:
            df["Cliente"] = df["Cliente"].fillna("").astype(str).str.strip().str.upper()

        cols_num = ["Importe Total", "Anticipo credito", "Anticipo credito sin IVA"]
        for col in cols_num:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    return df

def cargar_excel_odbc() -> dict[str, pd.DataFrame]:
    """Carga los archivos de Excel complementarios."""
    path_2 = os.getenv("ODBC_PATH_2", "")

    datos = {
        "cable_no_cable": cargar_cable_no_cable(),
        "agentes": cargar_agentes_act(),
        "anticipos": cargar_anticipos(),
        "canales": pd.DataFrame(),
        "catalogo": pd.DataFrame(),
    }

    try:
        if path_2:
            datos["canales"] = _leer_excel_si_existe(os.path.join(path_2, "Canales_Agentes.xlsx"))
            datos["catalogo"] = _leer_excel_si_existe(os.path.join(path_2, "Catalogo.xlsx"))
    except Exception as e:
        print(f"Error al leer los archivos Excel: {e}")

    return datos
