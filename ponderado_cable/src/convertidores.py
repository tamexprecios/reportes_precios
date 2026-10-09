import pandas as pd
import os


def cargar_convertidores():

    ruta_excel = os.path.join(
        os.path.dirname(__file__),
        "..",
        "convertidores",
        "CONVERTIDORES REPORTE PYTHON.xlsx"
    )

    df = pd.read_excel(
        ruta_excel,
        sheet_name="CONVERTIDORES",
        engine="openpyxl"
    )

    df["ARTICULO"] = (
        df["ARTICULO"]
        .astype(str)
        .str.strip()
    )

    return df[["ARTICULO", "KG/M"]]

if __name__ == "__main__":

    datos = cargar_convertidores()

    print(datos.head())

    print("TOTAL REGISTROS:", len(datos))

def cargar_convertidores_desnudo():

    ruta_excel = os.path.join(
        os.path.dirname(__file__),
        "..",
        "convertidores",
        "CONVERTIDORES DESNUDO.xlsx"
    )

    df = pd.read_excel(
        ruta_excel,
        sheet_name="Hoja1",
        engine="openpyxl"
    )

    df["item_no"] = (
        df["item_no"]
        .astype(str)
        .str.strip()
    )

    df["KG/M"] = pd.to_numeric(
        df["KG/M"],
        errors="coerce"
    ).fillna(0)

    return df[["item_no", "KG/M"]]