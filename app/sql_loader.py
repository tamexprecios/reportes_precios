import os
import pandas as pd
import pyodbc
from dotenv import load_dotenv

load_dotenv()


def get_db_connection():
    """Establece la conexión con SQL Server usando las variables del archivo .env."""
    server = os.getenv("DB_SERVER")
    database = os.getenv("DB_NAME")
    user = os.getenv("DB_USER")
    password = os.getenv("DB_PASSWORD")

    connection_string = (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={server};"
        f"DATABASE={database};"
        f"UID={user};"
        f"PWD={password}"
    )
    return pyodbc.connect(connection_string)


def cargar_datos_sql() -> pd.DataFrame:
    """Extrae los pedidos pendientes ('Pedido Tamex' y 'Pedido eCommerce') desde SQL Server."""
    query = """
          SELECT 
    ISNULL(a.Mov, '') AS Mov,      
    ISNULL(a.MovID, '') AS MovID, 
    ISNULL(a.Cliente, '') AS Cliente, 
    ISNULL(c.Nombre, '') AS NombreCliente, 
    ISNULL(a.FechaEmision, '') AS FechaEmision, 
    ISNULL(a.FechaRequerida, '') AS FechaRequerida,   
    ISNULL(b.Almacen, '') AS Almacen, 
    LTRIM(RTRIM(ISNULL(b.Articulo, ''))) AS Articulo, 
    e.Linea,
    e.Categoria,
    ISNULL(b.Precio, 0) AS Precio, 
    ISNULL(e.ABC, '') AS ABCGral,     
    ISNULL(d.ABC, '') AS ABCSuc,    
    ISNULL(b.Cantidad, 0) AS Cantidad,      
    ISNULL(b.CantidadPendiente, 0) AS CantidadPendiente, 
    LTRIM(RTRIM(a.Agente)) AS Agente,
    a.Moneda,
    (b.CantidadPendiente * b.Precio) AS ImpBruto,
    ((b.CantidadPendiente * b.Precio) * (ISNULL(b.DescuentoLinea, 0) / 100)) + 
    (((b.CantidadPendiente * b.Precio) - ((b.CantidadPendiente * b.Precio) * (ISNULL(b.DescuentoLinea, 0) / 100))) * (ISNULL(a.DescuentoGlobal, 0) / 100)) AS Descuento,
    (b.CantidadPendiente * b.Precio) -
    (((b.CantidadPendiente * b.Precio) * (ISNULL(b.DescuentoLinea, 0) / 100)) + 
    (((b.CantidadPendiente * b.Precio) - ((b.CantidadPendiente * b.Precio) * (ISNULL(b.DescuentoLinea, 0) / 100))) * (ISNULL(a.DescuentoGlobal, 0) / 100))) AS ImpNeto,
    ISNULL(a.DescuentoGlobal, 0) AS DescuentoGlobal,
    ISNULL(b.DescuentoLinea, 0) AS DescuentoLinea
    FROM Venta a WITH (NOLOCK)
    JOIN VentaD b WITH (NOLOCK) ON b.ID = a.ID
    JOIN Cte c WITH (NOLOCK) ON c.Cliente = a.Cliente
    JOIN ArtAlm d WITH (NOLOCK) ON d.Almacen = a.Almacen AND d.Articulo = b.Articulo
    JOIN Art e WITH (NOLOCK) ON e.Articulo = b.Articulo
    JOIN MovTipo     f ON f.Mov          = a.Mov
    WHERE f.Clave                      IN ('VTAS.P') 
    AND a.Estatus = 'PENDIENTE'
    AND ISNULL(b.CantidadPendiente, 0) <> 0 
    AND a.Mov IN ('Pedido Tamex', 'Pedido eCommerce')
    AND b.RenglonTipo IN ('N', 'C') 
    AND e.Tipo = 'NORMAL';
    """
    try:
        with get_db_connection() as conn:
            return pd.read_sql(query, conn)
    except Exception as e:
        print(f"Error al conectar con SQL Server: {e}")
        return pd.DataFrame()