"""Embed a QGIS default style in the QA review GeoPackage:
colors by qa_guess + a right/wrong/unsure dropdown for 'review'.

Usage: python scripts/qa_style.py data/qa/sp_review.gpkg
"""
import sqlite3
import sys

COLORS = {  # qa_guess -> RGB
    "condo": "31,120,180",       # blue: built, private
    "access_way": "255,200,0",   # yellow: looks like a street
    "municipal": "51,160,44",    # green: public area
    "inactive": "227,26,28",     # red: alert
}
CHOICES = ["right", "wrong", "unsure"]


def build_qml():
    """Write the QGIS style (QML) as text."""
    cats, syms = "", ""
    for i, (value, rgb) in enumerate(COLORS.items()):
        cats += f'<category value="{value}" symbol="{i}" label="{value}" render="true"/>'
        syms += (
            f'<symbol type="fill" name="{i}" alpha="0.6" clip_to_extent="1" force_rhr="0">'
            '<layer class="SimpleFill" enabled="1" pass="0" locked="0"><Option type="Map">'
            f'<Option name="color" type="QString" value="{rgb},255"/>'
            '<Option name="outline_color" type="QString" value="35,35,35,255"/>'
            '<Option name="outline_width" type="QString" value="0.3"/>'
            '<Option name="style" type="QString" value="solid"/>'
            '<Option name="outline_style" type="QString" value="solid"/>'
            '</Option></layer></symbol>'
        )
    choices = "".join(
        f'<Option type="Map"><Option name="{c}" type="QString" value="{c}"/></Option>'
        for c in CHOICES
    )
    return (
        "<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>"
        '<qgis version="3.44" styleCategories="Symbology|Fields|Forms">'
        '<renderer-v2 type="categorizedSymbol" attr="qa_guess" symbollevels="0" '
        'enableorderby="0" forceraster="0">'
        f"<categories>{cats}</categories><symbols>{syms}</symbols></renderer-v2>"
        '<fieldConfiguration><field name="review"><editWidget type="ValueMap">'
        '<config><Option type="Map"><Option name="map" type="List">'
        f"{choices}</Option></Option></config></editWidget></field></fieldConfiguration>"
        "</qgis>"
    )


def main():
    path = sys.argv[1]
    con = sqlite3.connect(path)
    table, geom = con.execute(
        "SELECT table_name, column_name FROM gpkg_geometry_columns"
    ).fetchone()

    # Same table layout QGIS itself creates
    con.execute("""CREATE TABLE IF NOT EXISTS layer_styles (
        id INTEGER PRIMARY KEY AUTOINCREMENT, f_table_catalog TEXT,
        f_table_schema TEXT, f_table_name TEXT, f_geometry_column TEXT,
        styleName TEXT, styleQML TEXT, styleSLD TEXT, useAsDefault BOOLEAN,
        description TEXT, owner TEXT, ui TEXT,
        update_time DATETIME DEFAULT CURRENT_TIMESTAMP)""")
    con.execute("""INSERT OR IGNORE INTO gpkg_contents (table_name, data_type, identifier)
        VALUES ('layer_styles', 'attributes', 'layer_styles')""")

    con.execute("DELETE FROM layer_styles WHERE f_table_name = ?", (table,))
    con.execute(
        """INSERT INTO layer_styles (f_table_catalog, f_table_schema, f_table_name,
        f_geometry_column, styleName, styleQML, styleSLD, useAsDefault, description)
        VALUES ('', '', ?, ?, 'qa_review', ?, '', 1, 'QA review style')""",
        (table, geom, build_qml()),
    )
    con.commit()
    con.close()
    print(f"default style written for layer '{table}' in {path}")


if __name__ == "__main__":
    main()
