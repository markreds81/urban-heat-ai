"""Read-only outline of the study area: the municipal boundary of Arezzo from the QGIS project.

Source: layer AREZZO_MUNICIPAL_BOUNDARY_QGIS in uhai.territorial_feature (EPSG:3003, imported with
importers/import_qgis_reference.py), the same boundary that defines the analysis grid and the rural
reference of the models. The outline is a visual reference only: it is simplified by 20 m in the
source CRS and then transformed explicitly to EPSG:4326 (RFC 7946).
"""
import json

LAYER_CODE = 'AREZZO_MUNICIPAL_BOUNDARY_QGIS'
SIMPLIFICATION_METRES = 20


class StudyAreaUnavailable(Exception):
    pass


async def study_area(conn):
    # The most recent import of the layer; a layer version is identified by its source SHA-256.
    async with conn.cursor() as cur:
        await cur.execute("""
            WITH layer AS (
                SELECT pkid, code, source_sha256 FROM uhai.territorial_layer
                WHERE code = %s ORDER BY imported_at DESC, pkid DESC LIMIT 1
            )
            SELECT l.code, l.source_sha256, f.source_feature_id,
                   coalesce(f.properties->>'nome', l.code) AS display_name,
                   f.properties->>'codcom' AS municipality_code,
                   ST_AsGeoJSON(ST_Transform(ST_Multi(ST_SimplifyPreserveTopology(f.geom, %s)), 4326), 7)
                       AS geometry
            FROM layer l JOIN uhai.territorial_feature f ON f.fk_territorial_layer = l.pkid
            ORDER BY f.source_feature_id
        """, (LAYER_CODE, SIMPLIFICATION_METRES))
        rows = await cur.fetchall()
    if not rows:
        raise StudyAreaUnavailable(f'Territorial layer {LAYER_CODE} has not been imported.')
    return {
        'type': 'FeatureCollection',
        'features': [
            {'type': 'Feature', 'id': row['source_feature_id'], 'geometry': json.loads(row['geometry']),
             'properties': {'display_name': row['display_name'], 'municipality_code': row['municipality_code']}}
            for row in rows],
        'metadata': {'source_layer': rows[0]['code'], 'source_sha256': rows[0]['source_sha256'],
                     'source_crs': 'EPSG:3003', 'output_crs': 'EPSG:4326',
                     'simplification_metres': SIMPLIFICATION_METRES},
    }
